#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""hand_run_mcx.py: a TOSSI Core MCX started by hand on this server (outside Kubernetes), and where its data is.
The deploy takes its data over once (so every installed app, which pins its CA, and every user keeps working), then
stops it so the pod can take its ports. Prints JSON: {"pid": null} when there is none, else
{"pid", "config", "certs": {name: path}, "users", "refresh", "groups", "files", "problems": [...]}. Nothing is changed.
Paths come from the running server's own configuration (its -cfg, relative paths against its working directory):
nothing about any server is assumed.
"""
import json
import os
import sys

CERT_FILES = ("ca.pem", "ca.key", "server.pem", "server.key")   # mcx-certs writes them side by side
DEFAULT_CFG = "/etc/mcx/mcxcfg.yaml"                           # tossi-mcx's own default


def _abs(path: str, cwd: str) -> str:
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(cwd, path))


def cfg_arg(argv: list[str]) -> str:
    """The configuration a tossi-mcx command line names (-cfg x, -cfg=x, --cfg ...), else its default."""
    for n, a in enumerate(argv):
        name, _, val = a.lstrip("-").partition("=")
        if a.startswith("-") and name == "cfg":
            if val:
                return val
            if n + 1 < len(argv):
                return argv[n + 1]
    return DEFAULT_CFG


def plan(cfg: dict, cwd: str, exists=os.path.exists) -> dict:
    """Where a hand-run server's data is, from its parsed configuration; problems name what cannot be taken over."""
    c = (cfg or {}).get("configuration") or {}
    ca, idms, md = c.get("clientAccess") or {}, c.get("idms") or {}, c.get("mcdata") or {}
    out: dict = {"certs": {}, "users": None, "refresh": None, "groups": None, "files": None, "problems": []}
    cert = ca.get("certFile")
    if not cert or not ca.get("keyFile") or not idms.get("signingKeyFile"):
        out["problems"].append("its configuration names no client certificate, key or IdMS signing key")
        return out
    d = os.path.dirname(_abs(cert, cwd))
    for f in CERT_FILES:
        out["certs"][f] = os.path.join(d, f)
    out["certs"]["server.pem"], out["certs"]["server.key"] = _abs(cert, cwd), _abs(ca["keyFile"], cwd)
    out["certs"]["idms-signing.key"] = _abs(idms["signingKeyFile"], cwd)
    missing = [f for f, p in out["certs"].items() if not exists(p)]
    if missing:
        out["problems"].append(f"its CA material is incomplete ({', '.join(missing)} not found next to its certificate)")
    if idms.get("usersFile"):
        out["users"] = _abs(idms["usersFile"], cwd)
        refresh = idms.get("refreshFile") or os.path.join(os.path.dirname(out["users"]), "idms-refresh.json")
        out["refresh"] = _abs(refresh, cwd) if exists(_abs(refresh, cwd)) else None
    if c.get("groupsFile") and exists(_abs(c["groupsFile"], cwd)):
        out["groups"] = _abs(c["groupsFile"], cwd)
    if md.get("filesDir") and exists(_abs(md["filesDir"], cwd)):
        out["files"] = _abs(md["filesDir"], cwd)
    return out


def _in_pod(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/cgroup") as fh:
            return "kubepods" in fh.read()
    except OSError:
        return True             # gone or unreadable: never treated as a hand-run server


def find() -> dict:
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as fh:
                argv = [a.decode(errors="replace") for a in fh.read().split(b"\0") if a]
            cwd = os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            continue
        if not argv or os.path.basename(argv[0]) != "tossi-mcx" or _in_pod(pid):
            continue
        cfg_path = _abs(cfg_arg(argv[1:]), cwd)
        try:
            import yaml                 # the deploy's Kubernetes client needs it: present on the core's server
            with open(cfg_path) as fh:
                cfg = yaml.safe_load(fh)
        except Exception as e:  # noqa: BLE001
            return {"pid": pid, "config": cfg_path, "problems": [f"its configuration cannot be read: {type(e).__name__}"]}
        return {"pid": pid, "config": cfg_path, **plan(cfg, cwd)}
    return {"pid": None}


if __name__ == "__main__":
    json.dump(find(), sys.stdout)
    sys.exit(0)
