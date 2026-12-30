# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0

import json
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import aif_gate
import llm

ROLE = "ran-deploy-agent"
SEEN, ANSWER, RAN = [], {}, []


class Proxy(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((self.path, self.headers["X-AIF-Proxy-Token"], body))
        self.send_response(ANSWER["code"])
        self.end_headers()
        self.wfile.write(json.dumps(ANSWER["body"]).encode())

    def log_message(self, *a):
        pass


def call(inp=None):
    d = Path(tempfile.mkdtemp())
    tools = {"deploy": (lambda a: RAN.append(a) or "done", "", {}, lambda a: a.get("action") != "check")}
    chat = llm.Chat(d / "chat.json", d / "llm.json", "", tools, d / "audit.jsonl")
    chat._run({"id": "1", "name": "deploy", "input": inp})
    return chat.items[-1]["result"], chat.items[-1]["error"]


def test_gate():
    aif_gate.DIR = Path(tempfile.mkdtemp())
    settings = aif_gate.DIR / f"{ROLE}.json"
    proxy = HTTPServer(("127.0.0.1", 0), Proxy)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()

    assert call({"stack": "secret"}) == ("done", False) and not SEEN

    settings.write_text(json.dumps({"url": f"http://127.0.0.1:{proxy.server_port}", "token": "t"}))
    ANSWER.update(code=200, body={"decision": "allow"})
    assert call({"stack": "secret", "action": "deploy"}) == ("done", False)
    assert SEEN[-1] == ("/anaf.ran_deploy_agent.namespace", "t", {
        "kind": "identity", "principal": ROLE, "tool": "deploy", "args": ["action", "stack"], "resource": "",
        "attributes": {"tier": "namespace", "destructive": True}})
    assert call({"action": "check"}) == ("done", False)
    assert SEEN[-1][2]["attributes"]["destructive"] is False
    assert len(RAN) == 3

    ANSWER.update(body={"decision": "deny", "reason": "tier"})
    assert call() == ("error: AIF refused deploy: tier", True)
    ANSWER.update(code=403, body={})
    assert call() == ("error: AIF refused deploy (HTTP 403)", True)
    ANSWER.update(code=1000)
    assert call()[0].startswith("error: AIF could not check deploy")
    proxy.shutdown()
    proxy.server_close()
    res, err = call()
    assert err and res.startswith("error: AIF could not check deploy")
    settings.write_text("{")
    res, err = call()
    assert err and res.startswith("error: AIF settings cannot be read")
    assert len(RAN) == 3


if __name__ == "__main__":
    test_gate()
    print("ok aif_gate")
