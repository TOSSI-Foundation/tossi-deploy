# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
""""Add a RAN" filled in by the agent: nothing to type, nothing to paste.

  found(...)        every gNB the TOSSI RAN deploy agent sees on the RAN clusters, as a ready "add a RAN" form: a name, the node's IP
                    (what SDNC mounts the RAN by), the gNB's remote-control address and port (what the adapter connects to), the next
                    free NETCONF NodePort, and the PM consumer (an rApp on the SMO that takes the adapter's POST /pm, if one runs)
  kubeconfig(...)   the RAN cluster's kubeconfig, made by the RAN deploy agent: the O1 agent's own account there, one namespace

A gNB already connected is listed with the RAN that has it. A gNB the O1 pod cannot reach (host network, remote control off) is
listed with the reason, never offered.
"""
from __future__ import annotations

import json
import re

PM_PREFER = ("kpi-monitoring", "congestion")       # rApps that take the O1 adapter's PM (their ASD: "POST /pm"), best first


def pm_consumer(cfg, w) -> dict | None:
    """An rApp on the SMO that takes PM: a NodePort Service in the rApps' namespace whose name says rapp. -> {url, rapp} or None.
    Its address is ves_host: the SMO's address, which the RANs' clusters reach (the VES collector's, too)."""
    if not cfg.ves_host:
        return None
    rc, out = w.smo_kubectl(f"-n {cfg.pm_namespace} get svc -o json", 30)
    if rc != 0:
        return None
    try:
        items = json.loads(out).get("items") or []
    except ValueError:
        return None
    found = []
    for s in items:
        name = (s.get("metadata") or {}).get("name", "")
        spec = s.get("spec") or {}
        if spec.get("type") != "NodePort" or "rapp" not in name or "manager" in name:
            continue
        port = next((p.get("nodePort") for p in spec.get("ports") or [] if p.get("nodePort")), None)
        if port:
            rank = next((i for i, k in enumerate(PM_PREFER) if k in name), len(PM_PREFER))
            found.append((rank, name, int(port)))
    if not found:
        return None
    rank, name, port = sorted(found)[0]
    return {"url": f"http://{cfg.ves_host}:{port}/pm", "rapp": re.sub(r"-nodeport$", "", name)}


def found(cfg, w, records: dict, sides: list[tuple]) -> dict:
    """-> {"available": bool, "why": str, "rans": [form...], "pm": {url, rapp} | None, "pm_by_smo": {smo: {url, rapp} | None}}"""
    st, ans = w.ran_agent("GET", "/o1/gnbs", timeout=60)
    if st != 200 or not isinstance(ans, dict):
        why = ans.get("detail") if isinstance(ans, dict) else ans
        return {"available": False, "why": f"the RAN deploy agent did not answer ({why or st})", "rans": [], "pm": None, "pm_by_smo": {}}
    pms = [(s, pm_consumer(c, sw)) for s, c, sw in sides]
    pm = pms[0][1] if len(pms) == 1 else None
    used_ports = {r.get("netconf_node_port") for r in records.values()}
    taken = {r["name"] for r in records.values()}
    out = []
    for g in ans.get("gnbs") or []:
        if not isinstance(g, dict):
            continue
        have = next((r["name"] for r in records.values()
                     if r.get("ws_host") == g.get("ws_host") and int(r.get("ws_port") or 0) == int(g.get("ws_port") or 0)), None)
        name = str(g.get("suggested_name") or "ran")
        base, n = name, 2
        while name in taken:                                   # two gNBs of one stack, or a RAN of that name already
            name = f"{base[:28]}-{n}"
            n += 1
        port = None
        if not have and g.get("usable"):
            port = next(x for x in range(cfg.node_port_base, 32768) if x not in used_ports)
            used_ports.add(port)
            taken.add(name)
        out.append({
            "name": name, "server": g.get("server", ""), "stack": g.get("stack", ""), "pod": g.get("pod", ""),
            "node_ip": g.get("node_ip", ""), "ws_host": g.get("ws_host", ""), "ws_port": int(g.get("ws_port") or 8001),
            "netconf_node_port": port, "pm_target": (pm or {}).get("url", ""),
            # the gNB's remote control is inside the RAN's cluster (a pod IP): the adapter reaches it there, this server may not
            "ws_in_cluster": not g.get("host_network"),
            "usable": bool(g.get("usable")) and not have, "added_as": have or "",
            "why": "" if g.get("usable") else str(g.get("why") or "the O1 pod cannot reach this gNB"),
        })
    out.sort(key=lambda x: (not x["usable"], x["name"]))
    return {"available": True, "why": "", "rans": out, "pm": pm, "pm_by_smo": {s["name"]: p for s, p in pms if s}}


def kubeconfig(cfg, w, server: str) -> str:
    """The RAN cluster's kubeconfig for the O1 agent's own account there, made by the RAN deploy agent. Raises ValueError with the reason."""
    st, ans = w.ran_agent("POST", "/o1/onboard", {"server": server}, timeout=90)
    if st == 200 and isinstance(ans, dict) and ans.get("kubeconfig"):
        return str(ans["kubeconfig"])
    why = ans.get("detail") if isinstance(ans, dict) else ans
    raise ValueError(f"the RAN deploy agent could not give access to {server}: {why or st}")
