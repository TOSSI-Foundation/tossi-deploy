# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""deps/aif/aif.yml run for real against a fake cluster, in a temporary folder: python3 -m pytest tools/test_aif.py"""
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ANSIBLE = shutil.which("ansible-playbook")
AGENTS = ["master-agent", "infra-agent", "tossicore-cp-agent", "tossicore-upf-agent", "ran-layers-agent", "smo-ops-agent", "ran-deploy-agent"]
SECRETS = {f"aif-{a}" for a in AGENTS} | {"aif-toolgateway", "aif-proxy"}

KUBECTL = """#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
t = Path(os.environ["FAKE"])
a = [x for x in sys.argv[3:] if not x.startswith("--request-timeout")]
line = " ".join(a)
if a[:1] == ["-n"]:
    a = a[2:]
s = json.loads((t / "state").read_text())
with (t / "calls").open("a") as f:
    f.write(line + "\\n")
if (t / "hang").read_text() and (t / "hang").read_text() in line:
    (t / "hanging").write_text("")
    time.sleep(60)
fail = (t / "fail").read_text()
if fail and (fail in line or fail == "everything"):
    sys.exit("boom at " + fail)
sec = s["secrets"]
def save(): (t / "state").write_text(json.dumps(s))
def refused(role):
    return s.get("ids", {}).get(s.get("creds", {}).get(role)) == "revoked"
def identity(files):
    env = next((f for f in files if f.endswith("/agent.env")), "")
    return next((x[10:] for x in Path(env).read_text().splitlines() if x.startswith("AGENT_DID=")), "") if env else ""
if a[:2] == ["get", "--raw"]:
    got = {"service": "x", "aif": "enforced" if s["tls"] and "enforce" in sec.get("aif-toolgateway", []) else "open" if s["tls"] else "off"}
    if s["old"]:
        got.pop("aif")
    print(json.dumps(got))
elif a[:2] == ["get", "namespace"] and s["ns"]:
    print("namespace/tossi-nms-aif")
elif a[:2] == ["get", "secret"] and a[2] in sec:
    print("secret/" + a[2])
elif a[:2] == ["get", "pods"] and "go-template" in line:
    print("\\n".join(f"aif-{r} {r}-1" for r in ("master-agent", "infra-agent")) if "$name" in line else "infra-agent-1")
elif a[:3] == ["get", "pods", "-l"]:
    print(a[3][4:] + "-1   0/1   CrashLoopBackOff   5   9m")
elif a[0] == "patch":
    d = json.loads(a[-1])["data"]
    keys = sec["aif-toolgateway"]
    sec["aif-toolgateway"] = [k for k in keys if k != "enforce"] + (["enforce"] if d["enforce"] else [])
elif a[0] == "delete":
    for n in a[1:]:
        sec.pop(n.split("/")[-1], None)
        if n == "tossi-nms-aif":
            s["ns"] = False
        if n == "deploy/aif-proxy":
            s["proxy"] = False
elif a[0] == "replace":
    new = json.load(sys.stdin)
    assert new["name"] in sec
    s["creds"][new["name"][4:]] = new["did"]
elif a[:3] == ["create", "secret", "generic"]:
    files = [x.split("=", 1)[1] for x in a[4:] if x.startswith("--from-file=")]
    if "--dry-run=client" in a:
        print(json.dumps({"name": a[3], "did": identity(files)}))
        sys.exit()
    if a[3] in sec:
        sys.exit("already exists")
    if identity(files):
        s.setdefault("creds", {})[a[3][4:]] = identity(files)
    assert all(Path(f.split("=")[-1]).stat().st_size for f in files)
    sec[a[3]] = [f.split("=")[0].split("/")[-1] for f in files]
elif a[:3] == ["rollout", "restart", "deploy/toolgateway"]:
    s["tls"] = "aif-toolgateway" in sec
elif a[0] == "apply":
    s["proxy"] = True
elif a[:2] == ["exec", "-i"]:
    save()
    import subprocess
    r = subprocess.run(a[a.index("--") + 1:], env={**os.environ, "PYTHONPATH": str(t / "pod"), "TMPDIR": str(t / "podtmp")})
    if r.returncode:
        sys.exit("command terminated with exit code 1")
elif a[0] == "exec" and "test" in a:
    there = "aif-infra-agent" in sec
    save()
    sys.exit(0 if there != ("!" in a) else 1)
elif a[0] == "exec" and refused(a[1].replace("deploy/", "").removesuffix("-1")):
    print("aif-check refused: AIF refused it (HTTP 403)", file=sys.stderr)
    sys.exit("command terminated with exit code 1")
save()
"""

PLAY = """#!/usr/bin/env python3
import json, os, re, subprocess, sys, time
from pathlib import Path
import yaml
t, f = Path(os.environ["FAKE"]), Path(sys.argv[-1][1:])
v = yaml.safe_load(f.read_text())
assert f.stat().st_mode & 0o777 == 0o600 and os.environ["ANSIBLE_CONFIG"] == str(Path.cwd() / "ansible.cfg")
assert all(re.fullmatch("[0-9a-f]{48}", x) for x in v["fabric"].values()) and len(set(v["fabric"].values())) == 2
(t / "seen").write_text(json.dumps(v))
s = json.loads((t / "state").read_text()); s["ns"] = True
(t / "state").write_text(json.dumps(s))
if (t / "hang").read_text() == "play":
    (t / "hanging").write_text("")
    subprocess.run(["sleep", "60"])
if (t / "fail").read_text() == "play":
    print("TASK [preflight : The ports are free] ***\\nfatal: [localhost]: FAILED! => " + json.dumps({"changed": False, "msg": "Something on this server holds the ports"}))
    sys.exit(2)
print("\\nTASK [preflight : The ports are free] ***\\nok: [localhost]")
ca, tls = Path(v["data_dir"], "organizations/fabric-ca/securityorg"), Path("../gateway/tls")
ca.mkdir(parents=True); tls.mkdir(parents=True)
(ca / "ca-cert.pem").write_text("ca")
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=g", "-addext", "subjectAltName=IP:127.0.0.1,IP:192.0.2.7",
                "-keyout", str(tls / "server.key"), "-out", str(tls / "server.crt")], check=True, capture_output=True)
"""

GO = """#!/usr/bin/env python3
import json, os, signal, sys, time
from pathlib import Path
if sys.argv[1] == "env":
    print("go1.99.0"); sys.exit()
if (Path(os.environ["FAKE"]) / "hang").read_text() == "provisioner":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    (Path(os.environ["FAKE"]) / "hanging").write_text("")
    time.sleep(60)
if (Path(os.environ["FAKE"]) / "fail").read_text() == "provisioner":
    sys.exit("identity service unreachable")
print("  \\x1b[34m→\\x1b[0m  Enrolling\\n        Connect: SECRET-OF-AGENT")
root = Path(sys.argv[sys.argv.index("--root") + 1])
state = Path(os.environ["FAKE"]) / "state"
s = json.loads(state.read_text())
ids = s.setdefault("ids", {})
for m in (root / sys.argv[sys.argv.index("--agents-dir") + 1]).glob("*.yaml"):
    out = root / "agents/provisioned" / m.stem
    out.mkdir(parents=True, exist_ok=True)
    did = f"{m.stem}-{len(ids)}"
    ids[did] = "active"
    for n in ("agent.env", "agent.crt", "agent.key"):
        (out / n).write_text(f"SECRET-OF-AGENT\\nAGENT_DID={did}\\n")
    (out / "agent.json").write_text(json.dumps({"agent_id": did}))
state.write_text(json.dumps(s))
"""


CURL = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
t = Path(os.environ["FAKE"])
s = json.loads((t / "state").read_text())
did, _, revoke = sys.argv[-1].removeprefix("https://localhost:18082/agents/").partition("/")
with (t / "calls").open("a") as f:
    f.write(f"identity service {did} {revoke}\\n")
if (t / "fail").read_text() == "identity service":
    sys.exit("connection refused")
if revoke:
    s["ids"][did] = "revoked"
    (t / "state").write_text(json.dumps(s))
print(json.dumps({"did": did, "status": s["ids"][did]}))
"""

POD = """import json, os
from pathlib import Path
AIF_ENV = "/nowhere"


def _aif():
    return Path(AIF_ENV).exists()


def identified(tool, args, tier):
    here = Path(AIF_ENV).parent
    env = dict(x.split("=", 1) for x in Path(AIF_ENV).read_text().splitlines() if "=" in x)
    assert [env[k] for k in ("AGENT_CERT_PATH", "AGENT_KEY_PATH", "GATEWAY_CA_PATH")] == [f"{here}/{n}" for n in ("agent.crt", "agent.key", "server.crt")]
    assert all(Path(env[k]).stat().st_size for k in ("AGENT_CERT_PATH", "AGENT_KEY_PATH", "GATEWAY_CA_PATH"))
    assert env["GATEWAY_URL"] == "https://192.0.2.7:19090" and here.stat().st_mode & 0o777 == 0o700
    t = Path(os.environ["FAKE"])
    (t / "asked").write_text(tier)
    assert env["AGENT_DID"].startswith(os.environ["AGENT_NAME"])
    if json.loads((t / "state").read_text())["ids"][env["AGENT_DID"]] == "revoked":
        return "aif-check refused: AIF refused it (HTTP 403)"
    return "aif-check refused: no token" if (t / "fail").read_text() == "pod" else ""
"""


class Proxy(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        token = (self.server.folder / "nms/host/token").read_text()
        role = self.path.removeprefix("/anaf.").removesuffix(".namespace").replace("_", "-")
        state = json.loads((self.server.folder / "state").read_text())
        ok = self.headers["X-AIF-Proxy-Token"] == token and role in AGENTS[-2:] and state["ids"].get(state["creds"].get(role)) == "active"
        self.send_response(200 if ok else 403)
        self.end_headers()
        self.wfile.write(b'{"decision": "allow"}')

    def log_message(self, *a):
        pass


pytestmark = pytest.mark.skipif(not ANSIBLE, reason="no ansible-playbook")


def marker(t):
    return "TOSSI_TEST_" + hashlib.sha1(str(t).encode()).hexdigest()


@contextmanager
def server(tmp_path):
    servers = [HTTPServer(("127.0.0.1", 0), Proxy) for _ in range(2)]
    swaps = {"/var/lib/tossi-nms-aif": f"{tmp_path}/nms", "/etc/tossi/aif": f"{tmp_path}/hostfiles", "/usr/local/go/bin": f"{tmp_path}/bin",
             "become: true": "become: false", " --chown=root:root": "", "delay: 5": "delay: 0", "sleep 5": "sleep 0", " 180": " 1",
             "/var/lib/tossi/deploy/platform": f"{tmp_path}/platform", "/run/lock/": f"{tmp_path}/", '"$(id -u)" = 0': "x",
             "TOSSI_NMS_AIF_JOB": marker(tmp_path), "sleep 2": "sleep 0", "19096": str(servers[0].server_port), "19097": str(servers[1].server_port)}
    shutil.copytree(ROOT / "deps/aif", tmp_path / "root/deps/aif")
    for f in (x for x in (tmp_path / "root/deps/aif").rglob("*") if x.is_file()):
        text = f.read_text()
        for old, new in swaps.items():
            text = text.replace(old, new)
        assert f.name == "own-ports.sh" or not re.search(r"/var/lib/tossi|/etc/tossi", text)
        f.write_text(text)
    (tmp_path / "bin").mkdir()
    for name, body in (("kubectl", KUBECTL), ("ansible-playbook", PLAY), ("go", GO), ("curl", CURL)):
        (tmp_path / "bin" / name).write_text(body)
        (tmp_path / "bin" / name).chmod(0o755)
    (tmp_path / "pod/TossiANAF_core").mkdir(parents=True)
    (tmp_path / "pod/TossiANAF_core/toolgateway.py").write_text(POD)
    (tmp_path / "podtmp").mkdir()
    src = tmp_path / "root/smo/tossi-aif"
    shutil.copytree(ROOT / "smo/tossi-aif", src, ignore=shutil.ignore_patterns("node_modules", "__pycache__", "tls", "provisioned", ".env"))
    for f in ("deploy/.env", "oauth/.env", "gateway/tls/server.crt", "agents/provisioned/x/agent.env"):
        (src / f).parent.mkdir(parents=True, exist_ok=True)
        (src / f).write_text("of the other AIF")
    (tmp_path / "root/smo-ops").symlink_to(ROOT / "smo-ops")
    (tmp_path / "state").write_text(json.dumps({"secrets": {}, "ns": False, "tls": False, "old": False, "proxy": False}))
    (tmp_path / "platform").mkdir()
    for name in ("fail", "hang", "calls"):
        (tmp_path / name).write_text("")
    for s in servers:
        s.folder = tmp_path
        threading.Thread(target=s.serve_forever, daemon=True).start()
    yield tmp_path
    for s in servers:
        s.shutdown()
        s.server_close()


@pytest.fixture
def here(tmp_path):
    with server(tmp_path) as t:
        yield t


def environment(t, **more):
    return {**os.environ, "PATH": f"{t}/bin:{os.environ['PATH']}", "FAKE": str(t), "ANSIBLE_CONFIG": str(ROOT / "ansible.cfg"),
            "ANSIBLE_LOCAL_TEMP": str(t / "tmp"), "ANSIBLE_REMOTE_TEMP": str(t / "tmp"), **more}


def begin(t, tag="install", fail="", hang="", **more):
    (t / "calls").write_text("")
    (t / "fail").write_text(fail)
    (t / "hang").write_text(hang)
    images = yaml.safe_load((ROOT / "release.yaml").read_text())["release"]["images"]
    extra = {"ROOT_DIR": str(t / "root"), "TossiANAF": {"namespace": "tossi-anaf"}, "release": {"images": images},
             "aif_state": str(t / "platform"), **more}
    (t / "hosts").write_text("[master_nodes]\nnode1 ansible_connection=local ansible_python_interpreter=/usr/bin/python3\n")
    return subprocess.Popen([ANSIBLE, "-i", str(t / "hosts"), str(t / "root/deps/aif/aif.yml"), "--tags", tag, "-e", json.dumps(extra)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=environment(t, **{marker(t): tag}))


def run(t, tag="install", fail="", **more):
    p = begin(t, tag, fail, **more)
    out = "".join(p.communicate(timeout=300))
    shown = [*re.findall('"(?:ca_admin|provisioner)_password": "(.*?)"', (t / "seen").read_text())] if (t / "seen").exists() else []
    for f in (t / "hostfiles").glob("*.json"):
        shown.append(json.loads(f.read_text())["token"])
    assert not [x for x in [*shown, "SECRET-OF-AGENT", "PRIVATE KEY"] if x in out]
    assert "TASK [" in out
    assert not list((t / "podtmp").iterdir())
    assert not re.search(r"TASK \[.*(running and ready|rollout|wait for)", out, re.I)
    return p.returncode, out, json.loads((t / "state").read_text())


def last_failure(out):
    return [x for x in out.splitlines() if x.startswith("fatal:")][-1]


def assert_off(t, state):
    assert (state["secrets"], state["ns"], state["proxy"]) == ({}, False, False)
    assert not (t / "nms").exists() and not (t / "hostfiles").exists()


def tree(folder):
    return {str(f.relative_to(folder)): f.read_bytes() for f in folder.rglob("*") if f.is_file()}


def test_aif_itself_stays_as_it_is_and_only_our_copy_gets_its_own_ports_and_folder(here):
    aif = tree(here / "root/smo/tossi-aif")
    rc, out, _ = run(here)
    assert rc == 0, out
    assert tree(here / "root/smo/tossi-aif") == aif
    ours = tree(here / "nms/home")
    assert {f.name[:-5] for f in (ROOT / "deps/aif/agents").iterdir()} == set(AGENTS) == {f.name[:-5] for f in (here / "nms/home/agents/platform").iterdir()}
    changed = {f for f in aif if f in ours and ours[f] != aif[f] and "tls/" not in f and not f.endswith(".env")}
    assert changed and all(f.startswith(("deploy/", "cmd/provision-agents/")) for f in changed)
    for f in changed:
        text = re.sub(rf"{here}/nms\b", "/var/lib/tossi-aif", ours[f].decode())
        assert re.sub(r"\b1(8080|8082|9090|9091)\b", r"\1", text) == aif[f].decode(), f
    assert not [f for f in ours if f.startswith(("deploy/", "cmd/provision-agents/")) and f.endswith((".yaml", ".yml", ".go")) and "_test" not in f
                and re.search(rb"\b(8080|8082|9090|9091)\b|/var/lib/tossi-aif\b", ours[f])]
    assert [x.split("=")[0] for x in ours["oauth/.env"].decode().splitlines()] == ["KEYCLOAK_ADMIN", "KEYCLOAK_ADMIN_PASSWORD", "KC_HTTP_PORT", "JAVA_OPTS_KC_HEAP"]
    assert "scale deploy/mcp-demo --replicas=0" in (here / "calls").read_text()


def test_an_aif_that_names_its_ports_in_another_way_is_not_installed(here):
    for f in (here / "root/smo/tossi-aif").rglob("*"):
        if f.is_file() and f.suffix in (".yaml", ".yml", ".go") and f.parts[-2] != "node_modules":
            f.write_bytes(re.sub(rb"\b(8080|8082|9090|9091)\b|/var/lib/tossi-aif\b", b"0", f.read_bytes()))
    rc, out, state = run(here)
    assert rc != 0 and "names its ports and its folder in another way now" in last_failure(out)
    assert_off(here, state)


def test_the_agents_may_only_do_what_their_role_needs():
    may = {**dict.fromkeys(AGENTS[:5], ["namespace", "api"]), **dict.fromkeys(AGENTS[5:], ["namespace"]), "infra-agent": ["namespace", "api", "host_privileged"]}
    for role, tiers in may.items():
        m = yaml.safe_load((ROOT / f"deps/aif/agents/{role}.yaml").read_text())
        assert m["name"] == role and m["scope"] == [f"anaf.{role.replace('-', '_')}.{t}" for t in tiers]
        assert (m["owner"], m["max_delegation_depth"], m["delegation_expires_hours"]) == ("tossi-nms@tossi.local", 1, 8760)


def test_on_renew_and_off(here):
    (here / "live").touch()
    for _ in range(2):
        rc, out, state = run(here, aif_out=str(here / "live"))
        assert rc == 0, out
        assert set(state["secrets"]) == SECRETS and "enforce" in state["secrets"]["aif-toolgateway"] and state["ns"] and state["proxy"]
    calls = (here / "calls").read_text().splitlines()
    at = lambda text: next(i for i, c in enumerate(calls) if text in c)  # noqa: E731
    assert at('"enforce":null') < at("delete secret aif-master-agent") < at("delete namespace") < at("create secret generic aif-toolgateway")
    assert at("rollout restart") < at("exec -i") < at("create secret generic aif-master-agent") < at("apply -f") < at("-- python3 -c") < at('"enforce":"MQ=="')
    assert [c for c in calls if "rollout restart" in c] == ["-n tossi-anaf rollout restart deploy/toolgateway"]
    assert not [c for c in calls if re.search(r"tossi-aif\b", c)]
    assert {f.name: f.stat().st_mode & 0o777 for f in (here / "hostfiles").iterdir()} == {"smo-ops-agent.json": 0o600, "ran-deploy-agent.json": 0o600}
    assert (here / "asked").read_text() == "host-privileged"
    assert (here / "live").read_text().splitlines()[-3:] == ["  TASK [preflight : The ports are free] ***", "  ok: [localhost]", "  →  Enrolling"]
    home = here / "nms/home"
    assert not (home / "deploy/.env").exists() and not (home / "agents/provisioned/x").exists()
    assert (home / "agents/provisioned/infra-agent/agent.env").read_text().splitlines()[-1] == \
        "GATEWAY_URL=https://192.0.2.7:19090"
    assert not re.search(r'/var/lib/tossi-aif|"tossi-aif"|\b(8080|9876|8082|9090|9091)\b', (here / "seen").read_text())
    d = yaml.safe_load((here / "nms/aif-proxy.yaml").read_text())
    pod = d["spec"]["template"]["spec"]
    assert d["spec"]["strategy"] == {"type": "Recreate"} and pod["hostNetwork"]
    assert {v["name"]: v["secret"]["secretName"] for v in pod["volumes"]} == {c["name"]: f"aif-{c['name']}" for c in pod["containers"]}
    for _ in range(2):
        rc, out, state = run(here, "uninstall")
        assert rc == 0, out
        assert_off(here, state)


FAILS = {"play": "Something on this server holds the ports", "provisioner": "identity service unreachable", "create secret generic aif-toolgateway": "boom",
         "create secret generic aif-infra-agent": "boom", "apply -f": "boom", "-- python3 -c": "boom", "pod": "aif-check refused: no token", '"enforce":"MQ=="': "boom"}


def test_any_failure_ends_with_it_off_and_the_first_reason(tmp_path):
    def one(n, fail):
        (tmp_path / str(n)).mkdir()
        with server(tmp_path / str(n)) as t:
            rc, out, state = run(t, fail=fail)
            assert rc != 0, fail
            assert_off(t, state)
            assert FAILS[fail] in last_failure(out)
            if fail == "pod":
                assert not re.search("create secret generic aif-(?!toolgateway)|apply -f", (t / "calls").read_text())
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, range(len(FAILS)), FAILS))


def test_agents_without_aif_support_are_left_alone(here):
    (here / "state").write_text(json.dumps({**json.loads((here / "state").read_text()), "old": True}))
    rc, out, _ = run(here)
    assert rc != 0 and "the installed TOSSI Agents have no AIF support" in out
    assert [c.split()[0] for c in (here / "calls").read_text().splitlines()] == ["get"]


def test_restart_goes_in_order_and_keeps_every_credential(here):
    before = {"secrets": {"aif-toolgateway": ["enforce"], "aif-infra-agent": ["agent.env"]}, "ns": True, "tls": True, "old": False, "proxy": True}
    (here / "state").write_text(json.dumps(before))
    rc, out, state = run(here, "restart")
    assert rc == 0 and state == before, out
    calls = [c for c in (here / "calls").read_text().splitlines() if "rollout" in c]
    assert [c.split()[1] for c in calls] == ["tossi-nms-aif"] * 16 + ["tossi-anaf"] * 2
    order = [c.split("deployment/", 1)[1].split()[0] for c in calls if "rollout status" in c]
    assert order == ["ca-securityorg", "ca-businessorg", "ca-auditorg", "orderer", "peer0-securityorg", "peer0-businessorg", "peer0-auditorg",
                     "cc-agentregistry", "cc-delegationchain", "cc-revocationmgr", "keycloak", "identity-service", "gateway", "aif-proxy"]
    assert ["restart" in c for c in calls] == [True] + [False] * 7 + [True] + [False] * 3 + [True] + [False] * 3 + [True, False]
    rc, out, state = run(here, "restart", fail="rollout status deployment/keycloak")
    assert rc != 0 and state == before
    assert "keycloak did not come back in 10 minutes: keycloak-1 0/1 CrashLoopBackOff" in last_failure(out)
    assert "aif-proxy" not in (here / "calls").read_text()


def test_restart_is_refused_while_it_is_off(here):
    rc, out, _ = run(here, "restart")
    assert rc != 0 and "AIF is off, there is nothing to restart" in last_failure(out)
    assert [c.split()[0] for c in (here / "calls").read_text().splitlines()] == ["get"]


def halt(t, kind, fail=""):
    (t / "calls").write_text("")
    (t / "fail").write_text(fail)
    p = subprocess.run([str(t / "root/deps/aif/files/stop.sh"), kind, str(t / "platform")], capture_output=True, text=True, env=environment(t), timeout=120)
    return p.returncode, p.stdout + p.stderr, json.loads((t / "state").read_text())


def alive(t):
    found = subprocess.run(f"grep -lz '^{marker(t)}=' /proc/[0-9]*/environ 2>/dev/null", shell=True, capture_output=True, text=True)
    return found.stdout.split()


def turned_on(t):
    (t / "state").write_text(json.dumps({"secrets": {**{x: ["agent.env"] for x in SECRETS}, "aif-toolgateway": ["ca.crt", "enforce"]},
                                         "ns": True, "tls": True, "old": False, "proxy": True}))
    for d in ("hostfiles", "nms/data"):
        (t / d).mkdir(parents=True)
    for name in ("aif.done", "aif.blocked"):
        (t / "platform" / name).write_text("x")


def assert_free(t, state, removed):
    assert set(state["secrets"]) <= {"aif-toolgateway"} and "enforce" not in state["secrets"].get("aif-toolgateway", []) and not state["proxy"]
    assert not (t / "hostfiles").exists() and not list((t / "platform").iterdir()) and not alive(t)
    if removed:
        assert_off(t, state)


def test_every_kind_of_stop_in_the_middle_of_a_turn_on(tmp_path):
    def one(n, kind, point):
        (tmp_path / str(n)).mkdir()
        with server(tmp_path / str(n)) as t:
            (t / "platform/aif.done").write_text("x")
            p = begin(t, hang=point)
            for _ in range(600):
                if (t / "hanging").exists():
                    break
                time.sleep(0.1)
            assert (t / "hanging").exists() and p.poll() is None and len(alive(t)) >= 3, (kind, point)
            (t / "hang").write_text("")
            rc, out, state = halt(t, kind)
            assert rc == 0, out
            assert p.wait(10) != 0
            assert "TASK [End the AIF job that is running]" in out and "TASK [The agents work as before AIF]" in out
            assert_free(t, state, kind != "disconnect")
            assert kind != "disconnect" or (state["ns"] and (t / "nms").exists())
            p.communicate()
    cases = [(k, x) for k in ("job", "disconnect", "remove") for x in ("play", "provisioner", "-- python3 -c")]
    with ThreadPoolExecutor(5) as pool:
        list(pool.map(one, range(len(cases)), *zip(*cases)))


def test_stop_of_a_running_aif_whose_own_pods_are_dead(here):
    turned_on(here)
    rc, out, _ = halt(here, "job")
    assert rc == 1 and "no AIF job is running" in last_failure(out) and (here / "hostfiles").exists()
    rc, out, state = halt(here, "disconnect", fail="tossi-nms-aif")
    assert rc == 0, out
    assert_free(here, state, False)
    assert state["ns"] and (here / "nms").exists() and "ledger and logs are still there" in out
    assert "annotate pods --all" in (here / "calls").read_text()
    for _ in range(2):
        rc, out, state = halt(here, "remove", fail="annotate")
        assert rc == 0, out
        assert_free(here, state, True)


def test_stop_without_kubernetes_says_what_is_left(here):
    turned_on(here)
    rc, out, state = halt(here, "remove", fail="everything")
    assert rc == 1 and "Kubernetes does not answer" in last_failure(out) and len(state["secrets"]) == len(SECRETS)
    assert not (here / "hostfiles").exists() and not list((here / "platform").iterdir()) and (here / "nms").exists()
    rc, out, state = halt(here, "remove", fail="delete namespace")
    assert rc == 1 and "the agents work as before AIF, but AIF was not removed completely" in last_failure(out)
    assert_free(here, state, False)
    assert halt(here, "whatever")[0] == 1


def test_stop_leaves_every_look_alike_alone(here):
    names = ["ansible-playbook -i inventory.ini aif.yml --tags install -e @/var/lib/tossi-aif/deploy/tossi-vars.yml",
             "helm upgrade --install tossi-aif /var/lib/tossi-aif/deploy/chart", "make tossi-aif-install", "make tossi-nms-install",
             "tossi-core deploy --yes", "tail -f /var/lib/tossi-nms-aif/vars.yml"]
    envs = [{}, {marker(here) + "S": "install"}, {"X": f"{marker(here)}=install"}, {}, {}, {}]
    others = [subprocess.Popen(["bash", "-c", f"exec -a '{n}' sleep 60"], env={"PATH": os.environ["PATH"], **e}) for n, e in zip(names, envs)]
    ours = subprocess.Popen(["setsid", "bash", "-c", f"env -u {marker(here)} setsid sleep 61.25 & wait"],
                            env={"PATH": os.environ["PATH"], marker(here): "restart"})
    turned_on(here)
    try:
        time.sleep(0.5)
        rc, out, state = halt(here, "job")
        assert rc == 0 and ours.wait(5) != 0, out
        assert_free(here, state, False)
        assert state["ns"] and [o.poll() for o in others] == [None] * len(others)
        assert subprocess.run(["pgrep", "-fx", "sleep 61.25"], capture_output=True).returncode == 1
    finally:
        for o in others:
            o.kill()
            o.wait()


def test_nothing_starts_while_a_stop_runs(here):
    turned_on(here)
    with open(here / "tossi-nms-aif.stop", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for tag in ("install", "restart"):
            rc, out, _ = run(here, tag)
            assert rc != 0 and "an emergency stop of AIF is running" in last_failure(out) and not (here / "calls").read_text()
        rc, out, _ = halt(here, "job")
        assert rc == 1 and "an emergency stop is running already" in last_failure(out)


def test_make_marks_the_job_and_hands_the_choice_to_the_stop(tmp_path):
    (tmp_path / "ansible-playbook").write_text('#!/bin/sh\necho "job=$TOSSI_NMS_AIF_JOB"\n')
    (tmp_path / "ansible-playbook").chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    for kind in ("install", "uninstall", "restart", "agent"):
        out = subprocess.run(["make", "-s", f"tossi-aif-{kind}"], cwd=ROOT, env=env, capture_output=True, text=True).stdout
        assert f"job={kind}\n" in out
    out = subprocess.run(["make", "-n", "tossi-aif-stop"], cwd=ROOT, env={**env, "KIND": "remove", "STATE": "/x"}, capture_output=True, text=True).stdout
    assert out.endswith('deps/aif/files/stop.sh "remove" "/x"\n')


def manage(t, action, agent, **more):
    return run(t, "agent", aif_action=action, aif_agent=agent, **more)


def ask_all(t):
    (t / "fail").write_text("")
    p = subprocess.run([str(t / "root/deps/aif/files/test.sh"), str(t / "platform")], capture_output=True, text=True, env=environment(t), timeout=120)
    return p.returncode, dict(x.split(": ", 1) for x in re.findall(r"TASK \[(.+?)\]", p.stdout) if ": " in x), p.stdout


def revoked(state):
    return {a for a in AGENTS if state["ids"][state["creds"][a]] == "revoked"}


def test_a_blocked_agent_stays_blocked_through_a_renewal_until_it_is_restored(here):
    assert run(here)[0] == 0
    fine = {**dict.fromkeys(AGENTS, "accepted"), **dict.fromkeys(AGENTS[2:5], "not running now")}
    assert ask_all(here)[:2] == (0, fine)
    listed = here / "platform/aif.blocked"
    for agent in ("master-agent", "ran-deploy-agent", "master-agent"):
        rc, out, state = manage(here, "block", agent)
        assert rc == 0 and f"TASK [Withdraw the identity of {agent}]" in out, out
    blocked = {"master-agent", "ran-deploy-agent"}
    assert revoked(state) == blocked == set(listed.read_text().split()) and len(listed.read_text().split()) == 2 and set(state["secrets"]) == SECRETS
    seen = {**fine, **dict.fromkeys(blocked, "refused, because it is blocked")}
    assert ask_all(here)[:2] == (0, seen)

    rc, out, state = run(here)
    assert rc == 0, out
    calls = (here / "calls").read_text()
    assert revoked(state) == blocked == set(listed.read_text().split())
    assert calls.index("/revoke".strip("/")) < calls.index('"enforce":"MQ=="') and ask_all(here)[:2] == (0, seen)

    for agent in ("master-agent", "ran-deploy-agent"):
        before, files = state["creds"], {f: f.read_bytes() for f in (here / "nms/home/agents/provisioned").rglob("*") if f.is_file() and agent not in str(f)}
        rc, out, state = manage(here, "restore", agent)
        assert rc == 0, out
        assert {a for a in AGENTS if state["creds"][a] != before[a]} == {agent} and all(f.read_bytes() == b for f, b in files.items())
        assert ("rollout restart deployment/aif-proxy" in (here / "calls").read_text()) == (agent == "ran-deploy-agent")
        blocked.discard(agent)
        assert revoked(state) == blocked == set(listed.read_text().split())
    assert ask_all(here)[:2] == (0, fine)

    assert manage(here, "block", "smo-ops-agent")[0] == 0
    p = begin(here, "agent", hang="exec -i", aif_action="block", aif_agent="infra-agent")
    for _ in range(300):
        if (here / "hanging").exists():
            break
        time.sleep(0.1)
    (here / "hang").write_text("")
    rc, out, state = halt(here, "job")
    assert rc == 0 and p.wait(10) != 0 and "AIF stays on as it is" in out and "enforce" in state["secrets"]["aif-toolgateway"] and listed.exists()
    p.communicate()
    rc, out, state = halt(here, "disconnect")
    assert rc == 0, out
    assert_free(here, state, False)


def test_an_agent_is_managed_only_as_asked_and_only_while_aif_is_on(here):
    assert "AIF is off, there is nothing to test" in ask_all(here)[2]
    rc, out, _ = manage(here, "block", "master-agent")
    assert rc != 0 and "AIF is off" in last_failure(out)
    assert run(here)[0] == 0
    before = (here / "state").read_text()
    for action, agent in (("block", "cu-agent"), ("block", ""), ("uninstall", "master-agent"), ("block", "master-agent;reboot")):
        rc, out, _ = manage(here, action, agent)
        assert rc != 0 and "AGENT one of master-agent, infra-agent" in last_failure(out)
    rc, out, _ = manage(here, "block", "master-agent", fail="identity service")
    assert rc != 0 and "could not be withdrawn: connection refused" in last_failure(out).replace("identity of master-agent ", "")
    assert (here / "state").read_text() == before and not (here / "platform/aif.blocked").exists()

    state = json.loads(before)
    state["ids"][state["creds"]["infra-agent"]] = "revoked"
    (here / "state").write_text(json.dumps(state))
    (here / "platform/aif.blocked").write_text("master-agent\n")
    rc, seen, out = ask_all(here)
    assert rc == 1 and seen["infra-agent"] == "refused although it should not be" and seen["master-agent"] == "accepted although it is blocked"
    assert seen["smo-ops-agent"] == "accepted" and "infra-agent refused although" in last_failure(out) and "master-agent accepted although" in last_failure(out)
