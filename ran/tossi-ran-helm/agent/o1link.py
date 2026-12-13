# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""What the O1 integration agent needs to connect a RAN to the SMO, found by this agent (it reaches every RAN cluster):

  gnbs(contexts, run)        every gNB/DU pod running on those clusters, with where its remote control answers (the address
                             the O1 adapter connects to), the node's address (the one SDNC mounts the RAN by) and its stack
  onboard(context, run)      the O1 agent's own account on one cluster, made once: namespace tossi-o1, a ServiceAccount that
                             may work only there (the same rights tools/onboard-ran.sh grants), and a kubeconfig for it

The pods are found as the NMS's RAN live backend finds them (frontend/live/ran-backend.mjs): label app.kubernetes.io/name in
(gnb, tossi-ran, du, tossi-ran-du), Running, with an IP. A pod on the pod network has its remote control at its pod IP; a
host-network one keeps it on the node's loopback (no authentication there: nms_block binds 127.0.0.1), which a pod of the O1
agent cannot reach, so it is listed with the reason and not offered. The port is the gNB config's remote_control.port (8001).
`run(argv, timeout, stdin) -> (rc, out, err)` is ran_agent.run, a fake in the tests.
"""
from __future__ import annotations

import base64
import ipaddress
import json
import re
import time
from urllib.parse import urlparse

import yaml

GNB_SELECTOR = "app.kubernetes.io/name in (gnb,tossi-ran,du,tossi-ran-du)"
NAMESPACE = "tossi-o1"
ACCOUNT = "o1-agent"
DEFAULT_PORT = 8001

# the O1 agent's rights on a RAN cluster: exactly what tools/onboard-ran.sh grants (o1-agent preflight checks the same verbs)
ACCOUNT_YAML = f"""apiVersion: v1
kind: ServiceAccount
metadata: {{name: {ACCOUNT}, namespace: {NAMESPACE}}}
---
apiVersion: v1
kind: Secret
metadata:
  name: {ACCOUNT}-token
  namespace: {NAMESPACE}
  annotations: {{kubernetes.io/service-account.name: {ACCOUNT}}}
type: kubernetes.io/service-account-token
---
apiVersion: rbac.authorization.k8s.io/v1
kind: Role
metadata: {{name: {ACCOUNT}, namespace: {NAMESPACE}}}
rules:
  - {{apiGroups: ["apps"], resources: ["deployments"], verbs: ["get", "list", "watch", "create", "update", "patch", "delete"]}}
  - {{apiGroups: [""], resources: ["services"], verbs: ["get", "list", "watch", "create", "update", "patch", "delete"]}}
  - {{apiGroups: [""], resources: ["pods"], verbs: ["get", "list", "watch"]}}
  - {{apiGroups: [""], resources: ["pods/log", "pods/proxy"], verbs: ["get"]}}
  - {{apiGroups: [""], resources: ["events"], verbs: ["get", "list"]}}
---
apiVersion: rbac.authorization.k8s.io/v1
kind: RoleBinding
metadata: {{name: {ACCOUNT}, namespace: {NAMESPACE}}}
subjects: [{{kind: ServiceAccount, name: {ACCOUNT}, namespace: {NAMESPACE}}}]
roleRef: {{apiGroup: rbac.authorization.k8s.io, kind: Role, name: {ACCOUNT}}}
"""


def _json(run, argv: list[str], timeout: int = 20) -> dict | None:
    rc, out, _ = run(argv, timeout)
    if rc:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def _remote_control(run, ctx: str, pod: dict) -> dict:
    """The gNB config's remote_control block, read from the pod's config ConfigMap (as ran-live reads it); {} when unreadable."""
    vol = next((v for v in pod["spec"].get("volumes") or [] if v.get("configMap") and "config" in v.get("name", "")), None)
    if not vol:
        return {}
    cm = _json(run, ["kubectl", "--context", ctx, "-n", pod["metadata"]["namespace"], "get", "configmap", vol["configMap"]["name"], "-o", "json"])
    for name, text in ((cm or {}).get("data") or {}).items():
        if not re.search(r"\.ya?ml$", name):
            continue
        try:
            cfg = yaml.safe_load(text) or {}
        except yaml.YAMLError:
            continue
        if isinstance(cfg, dict) and isinstance(cfg.get("remote_control"), dict):
            return cfg["remote_control"]
    return {}


def slug(text: str) -> str:
    """A RAN name the O1 agent takes (lower-case letters, digits, dashes; a letter first; 2 to 31 characters)."""
    s = re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    if not s or not s[0].isalpha():
        s = "ran-" + s
    return s[:31].rstrip("-") or "ran"


def gnbs(contexts: list[str], run, stacks_by_release: dict[tuple[str, str], str] | None = None) -> list[dict]:
    """Every gNB/DU pod on these clusters. stacks_by_release: (context, Helm release) -> the stack that runs it (from /running)."""
    found = []
    for ctx in contexts:
        pods = _json(run, ["kubectl", "--context", ctx, "--request-timeout=8s", "get", "pods", "-A", "-l", GNB_SELECTOR, "-o", "json"], 20)
        for p in (pods or {}).get("items") or []:
            st, spec, md = p.get("status") or {}, p.get("spec") or {}, p.get("metadata") or {}
            if st.get("phase") != "Running" or not st.get("podIP"):
                continue
            rc = _remote_control(run, ctx, p)
            host_net = bool(spec.get("hostNetwork"))
            port = int(rc.get("port") or DEFAULT_PORT)
            bind = str(rc.get("bind_addr") or ("127.0.0.1" if host_net else "0.0.0.0"))
            release = (md.get("labels") or {}).get("app.kubernetes.io/instance", "")
            stack = (stacks_by_release or {}).get((ctx, release), "")
            why = ""
            if rc and rc.get("enabled") is False:
                why = "the gNB's remote control is off (remote_control.enabled: false); deploy the stack again from the RAN Deploy tab, which turns it on"
            elif host_net and bind.startswith("127."):
                why = ("the gNB is on the host network and keeps its remote control on the node's loopback (no login there), "
                       "so the O1 pod cannot reach it")
            found.append({
                "suggested_name": slug(stack or release or md.get("name", "ran")),
                "server": ctx, "stack": stack, "release": release, "pod": md.get("name", ""), "namespace": md.get("namespace", ""),
                "node": spec.get("nodeName", ""), "node_ip": st.get("hostIP", ""),
                "ws_host": st.get("hostIP", "") if host_net else st.get("podIP", ""), "ws_port": port,
                "host_network": host_net, "usable": not why, "why": why,
            })
    return found


def _api_url(run, ctx: str) -> str:
    """The context's API server as another server reaches it: a loopback address (a kubeconfig made on the node) is replaced by
    the node's own InternalIP."""
    view = _json(run, ["kubectl", "config", "view", "--raw", "--minify", "--context", ctx, "-o", "json"], 10) or {}
    url = ((view.get("clusters") or [{}])[0].get("cluster") or {}).get("server", "")
    u = urlparse(url)
    try:
        loop = u.hostname in ("localhost",) or ipaddress.ip_address(u.hostname or "").is_loopback
    except ValueError:
        loop = False
    if url and loop:
        nodes = _json(run, ["kubectl", "--context", ctx, "--request-timeout=8s", "get", "nodes", "-o", "json"], 15) or {}
        ips = [a["address"] for n in nodes.get("items") or [] for a in (n.get("status") or {}).get("addresses") or [] if a.get("type") == "InternalIP"]
        if ips:
            url = f"{u.scheme}://{ips[0]}:{u.port or 6443}"
    return url


def onboard(ctx: str, run, sleep=time.sleep) -> dict:
    """The O1 agent's account on this cluster (made or kept) -> {"kubeconfig", "server_url"}; raises RuntimeError with the reason."""
    rc, _, err = run(["kubectl", "--context", ctx, "create", "namespace", NAMESPACE], 20)
    if rc and "AlreadyExists" not in err:
        raise RuntimeError(f"cannot make namespace {NAMESPACE} on {ctx}: {err.strip()[:200]}")
    rc, _, err = run(["kubectl", "--context", ctx, "apply", "-f", "-"], 30, ACCOUNT_YAML)
    if rc:
        raise RuntimeError(f"cannot make the O1 agent's account on {ctx}: {err.strip()[:200]}")
    token = ca = ""
    for _ in range(20):
        sec = _json(run, ["kubectl", "--context", ctx, "-n", NAMESPACE, "get", "secret", f"{ACCOUNT}-token", "-o", "json"]) or {}
        data = sec.get("data") or {}
        if data.get("token"):
            token, ca = base64.b64decode(data["token"]).decode(), data.get("ca.crt", "")
            break
        sleep(1)
    if not token:
        raise RuntimeError(f"the O1 agent's token was not made on {ctx} (the token controller did not fill {ACCOUNT}-token)")
    url = _api_url(run, ctx)
    if not url:
        raise RuntimeError(f"the API server's address of {ctx} is not in this agent's kubeconfig")
    cfg = {"apiVersion": "v1", "kind": "Config",
           "clusters": [{"name": "ran", "cluster": {"server": url, **({"certificate-authority-data": ca} if ca else {"insecure-skip-tls-verify": True})}}],
           "users": [{"name": ACCOUNT, "user": {"token": token}}],
           "contexts": [{"name": "ran", "context": {"cluster": "ran", "user": ACCOUNT, "namespace": NAMESPACE}}],
           "current-context": "ran"}
    return {"kubeconfig": yaml.safe_dump(cfg, sort_keys=False), "server_url": url}
