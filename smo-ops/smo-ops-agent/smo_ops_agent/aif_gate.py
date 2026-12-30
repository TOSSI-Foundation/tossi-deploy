# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import http.client
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

DIR = Path(os.environ.get("TOSSI_AIF_DIR", "/etc/tossi/aif"))


def refused(role: str, tool: str, args: dict | None, change: bool, resource: str = "") -> str:
    try:
        c = json.loads((DIR / f"{role}.json").read_text())
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as e:
        return f"AIF settings cannot be read: {e}"
    try:
        body = {"kind": "identity", "principal": role, "tool": tool, "args": sorted(args or {}), "resource": resource,
                "attributes": {"tier": "namespace", "destructive": change}}
        req = urllib.request.Request(f"{c['url']}/anaf.{role.replace('-', '_')}.namespace", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "X-AIF-Proxy-Token": c["token"]})
        with urllib.request.urlopen(req, timeout=10) as r:
            v = json.loads(r.read())
        return "" if v["decision"] == "allow" else f"AIF refused {tool}: {v.get('reason', '')}"
    except urllib.error.HTTPError as e:
        return f"AIF refused {tool} (HTTP {e.code})"
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException) as e:
        return f"AIF could not check {tool}: {e}"
