# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""Everything the agent does to the outside world, in one place: kubectl, HTTP, the gNB's WebSocket.

The engine and the checks only call these methods, so the tests replace this one class with a fake (tests/fakes.py).
"""
from __future__ import annotations

import base64
import json
import shlex
import ssl
import threading
import time
import urllib.error
import urllib.request

from . import wsprobe
from .config import Config
from .runner import RemoteRunner, Runner


class World:
    def __init__(self, cfg: Config, smo: dict | None = None):
        self.cfg, self.smo = cfg, smo
        self._sdnc = (0.0, None)          # (when it was looked up, (user, password) or None): see sdnc_login
        self._sdnc_lock = threading.Lock()
        self.sdnc_login_why = ""          # why the SMO's login could not be read, for the check that then gets a 401

    def at(self, cfg: Config, smo: dict) -> "World":
        return World(cfg, smo)

    # ---- kubectl --------------------------------------------------------------------------------------------------
    def kubectl(self, ran: dict, args: str, input_text: str | None = None, timeout: int = 60) -> tuple[int, str]:
        """kubectl on a RAN's cluster, with the RAN's own kubeconfig, in the agent's namespace. -> (rc, output)."""
        # every value from a RAN's record is quoted: a context or a path is never a shell word
        ctx = f" --context {shlex.quote(str(ran['context']))}" if ran.get("context") else ""
        cmd = f"kubectl --kubeconfig {shlex.quote(str(ran['kubeconfig']))}{ctx} -n {shlex.quote(self.cfg.namespace)} {args}"
        if input_text is not None:
            cmd = f"printf %s \"$KUBE_INPUT\" | {cmd}"
            return Runner({"KUBE_INPUT": input_text}).run(cmd, timeout)
        return Runner().run(cmd, timeout)

    def smo_kubectl(self, args: str, timeout: int = 60) -> tuple[int, str]:
        """kubectl on the SMO's cluster, on this server or another."""
        s = self.smo
        if s and not s["host"]:
            return RemoteRunner({"target": f"{s['user']}@{s['address']}", "port": s["port"], "key": f"{self.cfg.ssh_dir}/id_ed25519",
                                 "known_hosts": f"{self.cfg.ssh_dir}/known_hosts"}).run(f"kubectl {args}", timeout)
        env = {"KUBECONFIG": self.cfg.smo_kubeconfig} if self.cfg.smo_kubeconfig else {}
        return Runner(env).run(f"kubectl {args}", timeout)

    def sdnc_login(self, user: str | None, password: str | None) -> tuple[str | None, str | None]:
        """The login to send to SDNC. A password the operator set wins. None set: the SMO's own, read from its Secret
        (cached 60 s, so a changed password is followed; a miss is retried after 10 s, so a down cluster is not hammered)."""
        if self.cfg.sdnc_password:
            return user, password
        with self._sdnc_lock:
            at, got = self._sdnc
            if time.monotonic() - at > (60 if got else 10):
                got = self._read_sdnc_secret()
                self._sdnc = (time.monotonic(), got)
        if not got:
            return user, password
        return (user if self.cfg.sdnc_user_set else got[0]), got[1]

    def _read_sdnc_secret(self) -> tuple[str, str] | None:
        rc, out = self.smo_kubectl(f"-n {shlex.quote(self.cfg.sdnc_namespace)} get secret {shlex.quote(self.cfg.sdnc_login_secret)} -o json", 20)
        if rc:
            self.sdnc_login_why = f"the SMO's Secret {self.cfg.sdnc_namespace}/{self.cfg.sdnc_login_secret} cannot be read: {out.strip()[:160]}"
            return None
        try:
            data = json.loads(out)["data"]
            login = base64.b64decode(data["login"]).decode().strip()
            pw = base64.b64decode(data["password"]).decode().strip()
        except (ValueError, KeyError, TypeError):
            self.sdnc_login_why = f"the SMO's Secret {self.cfg.sdnc_namespace}/{self.cfg.sdnc_login_secret} has no login and password"
            return None
        self.sdnc_login_why = ""
        return (login, pw) if login and pw else None

    # ---- HTTP -----------------------------------------------------------------------------------------------------
    def http(self, method: str, url: str, user: str | None = None, password: str | None = None, body: str | None = None,
             content_type: str = "application/json", timeout: int = 15) -> tuple[int, str]:
        """-> (status, text). Status 0 when nothing answered: the text then says why."""
        req = urllib.request.Request(url, data=body.encode() if body is not None else None, method=method)
        if body is not None:
            req.add_header("Content-Type", content_type)
        if user is not None and url.startswith(self.cfg.sdnc_url):
            user, password = self.sdnc_login(user, password)
        if user is not None:
            req.add_header("Authorization", "Basic " + base64.b64encode(f"{user}:{password or ''}".encode()).decode())
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE   # the SMO's own collector: a self-signed certificate
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                return r.status, r.read().decode("utf8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf8", "replace")
        except (urllib.error.URLError, OSError, ValueError) as e:
            return 0, f"{type(e).__name__}: {getattr(e, 'reason', e)}"

    def ran_agent(self, method: str, path: str, body: dict | None = None, timeout: int = 60) -> tuple[int, object]:
        """The TOSSI RAN deploy agent (/api/deploy<path>, with its token). -> (status, JSON answer or the reason as text); 0: no answer."""
        if not self.cfg.ran_deploy_url:
            return 0, "the RAN deploy agent is not known to the O1 agent (TOSSI_O1_RAN_DEPLOY_URL)"
        return self._agent(f"{self.cfg.ran_deploy_url}/api/deploy{path}", self.cfg.ran_deploy_token, method, body, timeout)

    def smo_agent(self, method: str, path: str, body: dict | None = None, timeout: int = 60) -> tuple[int, object]:
        if not self.cfg.smo_deploy_url:
            return 0, "the SMO deploy agent is not known to the O1 agent (TOSSI_O1_SMO_DEPLOY_URL)"
        return self._agent(f"{self.cfg.smo_deploy_url}/api/smo{path}", self.cfg.smo_deploy_token, method, body, timeout)

    @staticmethod
    def _agent(url: str, token: str, method: str, body: dict | None, timeout: int) -> tuple[int, object]:
        req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None)
        req.add_header("Authorization", f"Bearer {token}")
        if body is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, f"answered {e.code}"
        except (urllib.error.URLError, OSError, ValueError) as e:
            return 0, f"{type(e).__name__}: {getattr(e, 'reason', e)}"

    # ---- the gNB --------------------------------------------------------------------------------------------------
    def gnb(self, host: str, port: int) -> dict:
        return wsprobe.probe(host, port, self.cfg.ws_probe_s)
