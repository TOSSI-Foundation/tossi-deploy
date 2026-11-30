#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""
tossi_switch.py — turns the TOSSI agents on and off (operator 2026-11-29: "we should not get so dependent on agents: the
on/off must not have a single point of failure"). It is not an agent: systemd listens on its port (tossi-switch.socket,
Accept=yes) and runs this program once per request, so nothing runs between requests and nothing can be down but systemd.

  GET  /api/switch          every TOSSI service of this server and every agent Deployment: on or off, and why not running
  POST /api/switch          {"name": "tossi-ran-deploy.service" | "tossi-anaf/cu-agent", "action": "start" | "stop" | "restart"}

Services (tossi-*.service, the core deploy agent included): start = enable --now, stop = disable --now (kept after a
reboot), restart. Agent Deployments (the agents' namespace, and the RAN layer agents in the NMS namespace): start = 1
replica (a running one is never changed), stop = 0, restart = a rollout. An agent the MDO's fleet gives to a watched stack
is marked `fleet`: the MDO starts it again while its stack runs. Token: TOSSI_SWITCH_TOKEN (Authorization: Bearer).
"""
from __future__ import annotations

import hmac
import json
import os
import re
import socket
import subprocess
import sys
from http.server import BaseHTTPRequestHandler

AGENTS_NS = os.getenv("TOSSIANAF_NAMESPACE", "tossi-anaf")
# the RAN layer agents run in the NMS namespace (deps/ran/ran-services.yml); only these Deployments of it are switched
EXTRA = [x for x in os.getenv("TOSSI_SWITCH_EXTRA", "tossi-nms/ran-agents").split(",") if "/" in x]
ADMINS = ("/etc/kubernetes/admin.conf", "/etc/rancher/rke2/rke2.yaml", "/etc/rancher/k3s/k3s.yaml")
ACTIONS = ("start", "stop", "restart")
FLEET = "agents.tossi.org/fleet-hash"   # the MDO fleet's annotation on the Deployments it manages (TossiANAF_core.names)
_SERVICE = re.compile(r"^tossi-[a-z0-9.-]{1,60}\.service$")
# TOSSI services that are not agents: never switched here (tossi-upf-net is the UPF's host network: off = no user plane)
SKIP = {x for x in os.getenv("TOSSI_SWITCH_SKIP", "tossi-upf-net.service").split(",") if x}
_DEPLOY = re.compile(r"^[a-z0-9-]{1,63}/[a-z0-9][a-z0-9.-]{0,62}$")


def _kube() -> list[str]:
    for f in ADMINS:
        if os.path.isfile(f) and os.path.getsize(f) > 0:
            return ["kubectl", "--kubeconfig", f]
    return ["kubectl"]


def _run(argv: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def _why(pods: list[dict], name: str) -> str:
    for p in pods:
        if not p["metadata"]["name"].startswith(name + "-"):
            continue
        for c in (p.get("status") or {}).get("containerStatuses") or []:
            w = ((c.get("state") or {}).get("waiting") or {}).get("reason")
            if w:
                return w
        if (p.get("status") or {}).get("phase") == "Pending":
            return "Pending"
    return ""


def _deployments(ns: str, only: set[str] | None, out: dict) -> None:
    rc, txt = _run([*_kube(), "-n", ns, "get", "deploy,pods", "-o", "json"])
    if rc != 0:
        out["errors"].append(f"{ns} cannot be read: {txt.strip()[:160]}")
        return
    items = json.loads(txt or "{}").get("items") or []
    pods = [i for i in items if i.get("kind") == "Pod"]
    for d in (i for i in items if i.get("kind") == "Deployment"):
        n = d["metadata"]["name"]
        if only is not None and n not in only:
            continue
        want = int((d.get("spec") or {}).get("replicas") or 0)
        ready = int((d.get("status") or {}).get("readyReplicas") or 0)
        out["agents"].append({"name": f"{ns}/{n}", "kind": "agent", "on": want > 0, "wanted": want, "ready": ready,
                              "state": "off" if want == 0 else "running" if ready >= want else "starting",
                              "why": "" if want == 0 or ready >= want else _why(pods, n),
                              "fleet": FLEET in ((d.get("metadata") or {}).get("annotations") or {})})


def listing() -> dict:
    out: dict = {"agents": [], "services": [], "errors": []}
    _deployments(AGENTS_NS, None, out)
    by_ns: dict[str, set[str]] = {}
    for x in EXTRA:
        ns, n = x.split("/", 1)
        by_ns.setdefault(ns, set()).add(n)
    for ns, names in by_ns.items():
        _deployments(ns, names, out)
    rc, txt = _run(["systemctl", "list-units", "tossi-*.service", "--all", "--no-legend", "--plain"])
    for line in (txt or "").splitlines() if rc == 0 else []:
        f = line.split()
        if len(f) >= 4 and _SERVICE.match(f[0]) and f[0] not in SKIP:
            out["services"].append({"name": f[0], "kind": "service", "on": f[2] in ("active", "activating"),
                                    "state": {"active": "running", "inactive": "off", "failed": "failed"}.get(f[2], f[2]),
                                    "why": "it stopped with an error" if f[2] == "failed" else ""})
    out["agents"].sort(key=lambda a: a["name"])
    return out


def act(name: str, action: str) -> tuple[int, dict]:
    if action not in ACTIONS or not (_SERVICE.match(name or "") or _DEPLOY.match(name or "")):
        return 400, {"ok": False, "why": "unknown action or name"}
    now = listing()
    cur = next((x for x in now["agents"] + now["services"] if x["name"] == name), None)
    if cur is None:
        return 404, {"ok": False, "why": f"no TOSSI agent or service named {name} on this server"}
    if action == "start" and cur["on"]:
        return 200, {"ok": True, "name": name, "action": action, "changed": False, "said": "already on: nothing changed"}
    if cur["kind"] == "service":
        verb = {"start": ["enable", "--now"], "stop": ["disable", "--now"]}.get(action, [action])
        argv = ["systemctl", *verb, name]
    else:
        ns, n = name.split("/", 1)
        argv = ([*_kube(), "-n", ns, "rollout", "restart", f"deployment/{n}"] if action == "restart" else
                [*_kube(), "-n", ns, "scale", f"deployment/{n}", f"--replicas={1 if action == 'start' else 0}"])
    rc, txt = _run(argv, 60)
    body = {"ok": rc == 0, "name": name, "action": action, "changed": rc == 0, "said": txt.strip()[-300:]}
    if rc == 0 and action == "stop" and cur.get("fleet"):
        body["note"] = "the MDO's fleet starts it again while its stack is watched"
    return (200 if rc == 0 else 500), body


class Handler(BaseHTTPRequestHandler):
    server_version = "tossi-switch"

    def log_message(self, fmt, *args):           # method, path, status only; never a body
        sys.stderr.write("%s %s\n" % (self.command, self.path))

    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authed(self) -> bool:
        tok = os.getenv("TOSSI_SWITCH_TOKEN", "")
        got = self.headers.get("Authorization", "")
        if tok and hmac.compare_digest(got.encode(), f"Bearer {tok}".encode()):
            return True
        self._send(401, {"ok": False, "why": "token required"})
        return False

    def do_GET(self):  # noqa: N802
        if not self._authed():
            return
        if self.path.split("?")[0] == "/api/switch":
            return self._send(200, listing())
        self._send(404, {"ok": False, "why": "no such endpoint"})

    def do_POST(self):  # noqa: N802
        if not self._authed():
            return
        if self.path != "/api/switch":
            return self._send(404, {"ok": False, "why": "no such endpoint"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(min(n, 4096)) or b"{}")
        except (ValueError, OSError):
            return self._send(400, {"ok": False, "why": "the request is not JSON"})
        self._send(*act(str(body.get("name") or ""), str(body.get("action") or "")))


def main() -> None:
    """One request on the connection systemd hands over as stdin (socket activation, Accept=yes)."""
    sock = socket.socket(fileno=sys.stdin.fileno())
    try:
        Handler(sock, sock.getpeername(), None)
    finally:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        sock.close()


if __name__ == "__main__":
    main()
