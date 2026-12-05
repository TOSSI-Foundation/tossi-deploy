#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""
tossi_agent_control.py — TOSSI Agent Control: the deploy agents (systemd services on this server) on and off for the NMS.
The TOSSI Agents run in Kubernetes and the NMS turns them on and off itself; a pod cannot run systemctl on the server, so
only the services come here (operator 2026-11-30). It is not an agent: systemd listens on its port
(tossi-agent-control.socket, Accept=yes) and runs this program once per request, so nothing runs between requests.

  GET  /api/agent-control   the TOSSI services of this server: on or off, and why not running
  POST /api/agent-control   {"name": "tossi-ran-deploy.service", "action": "start" | "stop" | "restart"}

start = enable --now, stop = disable --now (kept after a reboot), restart. Token: TOSSI_AGENT_CONTROL_TOKEN (Bearer).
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

ACTIONS = ("start", "stop", "restart")
_SERVICE = re.compile(r"^tossi-[a-z0-9.-]{1,60}\.service$")
# TOSSI services that are not agents: never switched here (tossi-upf-net is the UPF's host network: off = no user plane)
SKIP = {x for x in os.getenv("TOSSI_AGENT_CONTROL_SKIP", "tossi-upf-net.service").split(",") if x}


def _run(argv: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def listing() -> dict:
    out: dict = {"services": [], "errors": []}
    rc, txt = _run(["systemctl", "list-units", "tossi-*.service", "--all", "--no-legend", "--plain"])
    for line in (txt or "").splitlines() if rc == 0 else []:
        f = line.split()
        if len(f) >= 4 and _SERVICE.match(f[0]) and f[0] not in SKIP:
            out["services"].append({"name": f[0], "kind": "service", "on": f[2] in ("active", "activating"),
                                    "state": {"active": "running", "inactive": "off", "failed": "failed"}.get(f[2], f[2]),
                                    "why": "it stopped with an error" if f[2] == "failed" else ""})
    # a service turned off here is disabled and stopped, and systemd then unloads it: list-units no longer has it, and
    # the NMS said "not installed" with its switch blocked (operator 2026-12-05). Every installed unit file is listed.
    seen = {x["name"] for x in out["services"]}
    rc, txt = _run(["systemctl", "list-unit-files", "tossi-*.service", "--no-legend", "--plain"])
    for line in (txt or "").splitlines() if rc == 0 else []:
        f = line.split()
        if len(f) >= 2 and _SERVICE.match(f[0]) and f[0] not in SKIP and f[0] not in seen and f[1] in ("enabled", "disabled"):
            out["services"].append({"name": f[0], "kind": "service", "on": False, "state": "off", "why": ""})
    return out


def act(name: str, action: str) -> tuple[int, dict]:
    if action not in ACTIONS or not _SERVICE.match(name or ""):
        return 400, {"ok": False, "why": "unknown action or name"}
    now = listing()
    cur = next((x for x in now["services"] if x["name"] == name), None)
    if cur is None:
        return 404, {"ok": False, "why": f"no TOSSI service named {name} on this server"}
    if action == "start" and cur["on"]:
        return 200, {"ok": True, "name": name, "action": action, "changed": False, "said": "already on: nothing changed"}
    verb = {"start": ["enable", "--now"], "stop": ["disable", "--now"]}.get(action, [action])
    argv = ["systemctl", *verb, name]
    rc, txt = _run(argv, 60)
    body = {"ok": rc == 0, "name": name, "action": action, "changed": rc == 0, "said": txt.strip()[-300:]}
    return (200 if rc == 0 else 500), body


class Handler(BaseHTTPRequestHandler):
    server_version = "tossi-agent-control"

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
        tok = os.getenv("TOSSI_AGENT_CONTROL_TOKEN", "")
        got = self.headers.get("Authorization", "")
        if tok and hmac.compare_digest(got.encode(), f"Bearer {tok}".encode()):
            return True
        self._send(401, {"ok": False, "why": "token required"})
        return False

    def do_GET(self):  # noqa: N802
        if not self._authed():
            return
        if self.path.split("?")[0] == "/api/agent-control":
            return self._send(200, listing())
        self._send(404, {"ok": False, "why": "no such endpoint"})

    def do_POST(self):  # noqa: N802
        if not self._authed():
            return
        if self.path != "/api/agent-control":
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
