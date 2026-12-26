# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import dataclasses
import json
import os
import re
import threading
import time

FRESH_S = 300
ASKED_S = 20
LOOKING = "the SMO deploy agent is still looking at the servers: look again in a moment"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
ADDR = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-]{0,252}")
USER = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
SMO_KINDS = ("ours", "has-smo")


class NoSmo(ValueError):
    pass


class Smos:
    def __init__(self, cfg, w, clock=time.monotonic):
        self.cfg, self.w, self.clock = cfg, w, clock
        self._path = cfg.state_dir / "smos.json"
        self._lock = threading.Lock()
        self._at: float | None = None
        self._tried: float | None = None
        self._ask: threading.Thread | None = None
        self._bound: dict[str, tuple] = {}
        self.why = LOOKING if self.dynamic else ""
        try:
            self._all = {s["name"]: s for s in json.loads(self._path.read_text())}
        except (OSError, ValueError, KeyError, TypeError):
            self._all = {}

    @property
    def dynamic(self) -> bool:
        return bool(self.cfg.smo_deploy_url)

    def _refresh(self) -> None:
        got = self._fetch()
        with self._lock:
            self._tried = self.clock()
            if got is None:
                return
            for name, old in self._all.items():
                if name not in got:
                    got[name] = {**old, "gone": True}
            self._all, self._at = got, self.clock()
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(list(got.values()), indent=1))
            os.replace(tmp, self._path)

    def _fetch(self) -> dict | None:
        st, targets = self.w.smo_agent("GET", "/targets", timeout=20)
        st2, look = self.w.smo_agent("GET", "/servers", timeout=130) if st == 200 else (st, targets)
        if st != 200 or st2 != 200 or not isinstance(targets, dict) or not isinstance(look, dict):
            why = look.get("detail") if isinstance(look, dict) else look
            self.why = f"the SMO deploy agent did not answer ({why or st2})"
            return None
        self.why = ""
        kinds = {s.get("name"): s for s in look.get("servers") or [] if isinstance(s, dict)}
        out = {}
        for t in targets.get("servers") or []:
            name, addr, user = str(t.get("name") or ""), str(t.get("address") or ""), str(t.get("user") or "root")
            if not NAME.fullmatch(name) or not ADDR.fullmatch(addr) or not USER.fullmatch(user):
                continue
            s, old = kinds.get(name) or {}, self._all.get(name)
            kind = s.get("kind")
            e = {"name": name, "address": addr, "user": user, "port": int(t.get("port") or 22), "host": bool(t.get("host")), "reachable": True, "gone": False}
            if kind in SMO_KINDS:
                out[name] = {**e, "phase": (s.get("facts") or {}).get("phase") or "", "ours": kind == "ours"}
            elif kind in (None, "unreachable", "no-sudo") and old and not old.get("gone"):
                out[name] = {**old, **e, "reachable": False}
        return out

    def refresh(self, wait: float = 0) -> None:
        if not self.dynamic:
            return
        with self._lock:
            now = self.clock()
            fresh = self._at is not None and now - self._at < (ASKED_S if wait else FRESH_S)
            if not fresh and not (self._ask and self._ask.is_alive()) and (self._tried is None or now - self._tried >= 10):
                self._ask = threading.Thread(target=self._refresh, daemon=True, name="o1-smos")
                self._ask.start()
            t = self._ask
        if t and wait and not fresh:
            t.join(wait)

    def listing(self, wait: float = 0) -> list[dict]:
        self.refresh(wait)
        with self._lock:
            return [dict(s) for s in self._all.values() if not s.get("gone")]

    def pick(self, name: str = "", wait: float = 0) -> dict:
        found = self.listing(wait)
        if name:
            s = next((x for x in found if x["name"] == name), None)
            if s:
                return s
            raise NoSmo(f"there is no SMO on {self.label(name)} now" + (f" ({self.why})" if self.why else "") + self._offer(found))
        if len(found) == 1:
            return found[0]
        if not found:
            raise NoSmo(self.why or "no SMO is installed on any server the TOSSI agents reach")
        raise NoSmo(f"{len(found)} SMOs are installed, and none is chosen for this RAN" + self._offer(found))

    @staticmethod
    def _offer(found: list[dict]) -> str:
        return ": choose one of " + ", ".join(x["address"] for x in found) if found else ""

    def known(self, name: str) -> dict | None:
        with self._lock:
            s = self._all.get(name)
        return dict(s) if s else None

    def label(self, name: str) -> str:
        s = self.known(name)
        return s["address"] if s else name

    def side(self, smo: dict) -> tuple:
        key = (smo["address"], smo["user"], smo["port"], smo["host"])
        got = self._bound.get(smo["name"])
        if not got or got[0] != key:
            if smo["host"]:
                cfg = dataclasses.replace(self.cfg, ves_host=self.cfg.ves_host or smo["address"])
            else:
                cfg = dataclasses.replace(self.cfg, sdnc_url=f"http://{smo['address']}:{self.cfg.sdnc_port}", ves_host=smo["address"],
                                          sdnc_user="admin", sdnc_user_set=False, sdnc_password="", smo_kubeconfig="")
            got = self._bound[smo["name"]] = (key, cfg, self.w.at(cfg, smo))
        return got[1], got[2]
