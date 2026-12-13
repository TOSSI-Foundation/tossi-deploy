# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""ChartMuseum for rApp onboarding, the way UNMS expects it, and its registration with the ACM Kubernetes participant.

UNMS uploads the Helm chart inside an rApp CSAR to ChartMuseum (POST /api/charts); at deploy time the ACM Kubernetes
participant downloads it from there and runs helm install. UNMS and the CSARs use exactly
http://chartmuseum.nonrtric:8080 (Service "chartmuseum", namespace "nonrtric", port 8080, at the root path), and the
participant installs only from repos on its allowed list. Without both, onboarding fails with
"getaddrinfo ENOTFOUND chartmuseum.nonrtric" and the deploy preflight "chartmuseum whitelisted in K8S participant" fails.

Installs nothing else and changes nothing else: never O-RAN SC's install-base.sh (a host program on 8879 under /charts),
never a helm upgrade of onap-policy, never a CSAR. The participant's allowed list is edited in its ConfigMap only; that
edit is not in the onap-policy Helm values, so a helm upgrade of that release removes it (its permanent place is the value
policy-clamp-ac-k8s-ppnt.repoList.helm.repos, listing all three repos) — every job says so.
"""
from __future__ import annotations

import base64
import io
import shlex
import zipfile
from pathlib import Path

NS, SVC, PORT = "nonrtric", "chartmuseum", 8080
URL = f"http://{SVC}.{NS}:{PORT}"
IMAGE = "ghcr.io/helm/chartmuseum:v0.16.2"
CURL_IMAGE = "curlimages/curl:8.14.1"
PPNT_NS, PPNT_CM, PPNT_KEY = "onap", "onap-policy-clamp-ac-k8s-ppnt-configmap", "KubernetesParticipantParameters.yaml"
PPNT_LABEL = "app=policy-clamp-ac-k8s-ppnt"
UNMS_NS = UNMS_DEPLOY = "tossi-unms"
TEST_CSAR = Path(__file__).parent / "testdata" / "pci-hofr-rapp-2.0.0.csar"
TEST_CHART, TEST_VERSION = "pci-hofr-rapp", "2.0.0"
HELM_NOTE = ("note: the participant's allowed list was edited in its ConfigMap only; it is not in the onap-policy Helm "
             "values, so a future helm upgrade of that release removes it. Its permanent place is the value "
             "policy-clamp-ac-k8s-ppnt.repoList.helm.repos (list all three repos there: kong, bitnami, chartmuseum).")

MANIFEST = f"""apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: chartmuseum-charts
  namespace: {NS}
spec:
  accessModes: [ReadWriteOnce]
__SC__
  resources:
    requests:
      storage: 2Gi
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: {SVC}
  namespace: {NS}
  labels: {{app: {SVC}}}
spec:
  replicas: 1
  strategy: {{type: Recreate}}
  selector:
    matchLabels: {{app: {SVC}}}
  template:
    metadata:
      labels: {{app: {SVC}}}
    spec:
      containers:
      - name: {SVC}
        image: {IMAGE}
        ports:
        - containerPort: {PORT}
        env:
        - {{name: STORAGE, value: local}}
        - {{name: STORAGE_LOCAL_ROOTDIR, value: /charts}}
        - {{name: DISABLE_API, value: "false"}}
        - {{name: ALLOW_OVERWRITE, value: "true"}}
        readinessProbe:
          httpGet: {{path: /health, port: {PORT}}}
        volumeMounts:
        - {{name: charts, mountPath: /charts}}
      volumes:
      - name: charts
        persistentVolumeClaim: {{claimName: chartmuseum-charts}}
---
apiVersion: v1
kind: Service
metadata:
  name: {SVC}
  namespace: {NS}
  labels: {{app: {SVC}}}
spec:
  selector: {{app: {SVC}}}
  ports:
  - {{name: http, port: {PORT}, targetPort: {PORT}}}
"""

# what is there now, one line each (read-only)
LOOK = (
    f'echo "@@NS $(kubectl get ns {NS} -o name 2>/dev/null)"; '
    f'echo "@@CM $(kubectl -n {PPNT_NS} get cm {PPNT_CM} -o name 2>/dev/null)"; '
    f"echo \"@@WL $(kubectl -n {PPNT_NS} get cm {PPNT_CM} -o jsonpath='{{.data.KubernetesParticipantParameters\\.yaml}}' "
    f"2>/dev/null | grep -c '{URL}')\"; "
    f"echo \"@@SVC $(kubectl -n {NS} get svc {SVC} -o jsonpath='{{.spec.ports[0].port}}' 2>/dev/null)\"; "
    f"echo \"@@READY $(kubectl -n {NS} get endpoints {SVC} -o jsonpath='{{.subsets[*].addresses[*].ip}}' 2>/dev/null | wc -w)\"; "
    f"echo \"@@UNMS $(kubectl -n {UNMS_NS} get pods -o jsonpath='{{.items[0].metadata.name}}' 2>/dev/null)\"; "
    f"echo \"@@ENV $(kubectl -n {UNMS_NS} get pods -o jsonpath='{{range .items[0].spec.containers[0].env[*]}}"
    f"{{.name}}={{.value}} {{end}}' 2>/dev/null)\"; "
    f"echo \"@@DNS $(kubectl -n {UNMS_NS} get pods -o jsonpath='{{.items[0].spec.hostNetwork}}/"
    f"{{.items[0].spec.dnsPolicy}}' 2>/dev/null)\""
)


def parse(out: str) -> dict:
    v: dict = {}
    for line in (out or "").splitlines():
        if line.startswith("@@"):
            k, _, rest = line[2:].partition(" ")
            v[k] = rest.strip()
    env = dict(x.split("=", 1) for x in (v.get("ENV") or "").split() if "=" in x)
    return {"ns": bool(v.get("NS")), "cm": bool(v.get("CM")), "whitelisted": (v.get("WL") or "0").isdigit() and int(v.get("WL") or 0) > 0,
            "svc_port": v.get("SVC") or "", "ready": (v.get("READY") or "0").isdigit() and int(v.get("READY") or 0) > 0,
            "unms": bool(v.get("UNMS")), "env": env, "dns": v.get("DNS") or ""}


def look(sh) -> dict:
    return parse(sh(LOOK, 60)[1])


def unms_address_problem(st: dict) -> str:
    """'' when UNMS reaches ChartMuseum at the address the participant and the CSARs use; else why not."""
    if not st["unms"]:
        return ""
    repo = st["env"].get("CHART_REPO_ADDRESS")
    if repo and repo.rstrip("/") != URL:
        return f"UNMS's CHART_REPO_ADDRESS is {repo}; it must be {URL} (the address the participant and the CSARs use)"
    host_net, _, dns = st["dns"].partition("/")
    if host_net == "true" and dns != "ClusterFirstWithHostNet" and not st["env"].get("CHARTMUSEUM_URL"):
        return ("UNMS runs in the host's network without cluster DNS, so chartmuseum.nonrtric does not resolve for it: "
                "its CHARTMUSEUM_URL must be the Service's ClusterIP")
    return ""


def status(st: dict) -> dict:
    """ChartMuseum as the UNMS page's own card shows it: state ready | incomplete | blocked, what is missing, why it cannot
    be installed (a precondition of the spec: stop and report, never work around), and what can be done."""
    blocked = ""
    if not st["ns"]:
        blocked = f"namespace {NS} does not exist: deploy the SMO's Non-RT RIC first"
    elif not st["cm"]:
        blocked = f"ConfigMap {PPNT_CM} is not in namespace {PPNT_NS} (UNMS reads that exact name): deploy the SMO with the ACM Kubernetes participant first"
    addr = unms_address_problem(st)
    if not blocked and addr and "CHART_REPO_ADDRESS" in addr:
        blocked = addr
    running = st["svc_port"] == str(PORT) and st["ready"]
    missing = []
    if st["ns"] and st["svc_port"] != str(PORT):
        missing.append(f"ChartMuseum is not installed (no Service {SVC}.{NS}:{PORT})")
    elif st["ns"] and not st["ready"]:
        missing.append("ChartMuseum is installed but not ready")
    if st["cm"] and not st["whitelisted"]:
        missing.append("the ACM Kubernetes participant does not allow it yet")
    if addr and not blocked:
        missing.append(addr)
    state = "blocked" if blocked else ("ready" if not missing else "incomplete")
    return {"state": state, "url": URL, "image": IMAGE, "running": running, "registered": st["whitelisted"],
            "unms": st["unms"], "missing": missing, "blocked": blocked,
            "can_install": not blocked, "can_verify": running and not blocked}


def test_chart() -> bytes:
    """The Helm chart inside the test CSAR (Artifacts/Deployment/HELM/*.tgz)."""
    with zipfile.ZipFile(io.BytesIO(TEST_CSAR.read_bytes())) as z:
        name = next(n for n in z.namelist() if n.startswith("Artifacts/Deployment/HELM/") and n.endswith(".tgz"))
        return z.read(name)


_WAIT_POD = f"""set -u
for i in $(seq 1 60); do
  R=$(kubectl -n {NS} get pods -l app={SVC} -o jsonpath='{{range .items[*]}}{{.status.containerStatuses[0].ready}} {{.status.containerStatuses[0].state.waiting.reason}}{{"\\n"}}{{end}}' 2>/dev/null | tail -1)
  case "$R" in
    true*) echo "ChartMuseum pod ready"; exit 0 ;;
    *ImagePullBackOff*|*ErrImagePull*) echo "STOP: the image {IMAGE} cannot be pulled (no internet access from this cluster?)"; kubectl -n {NS} describe pod -l app={SVC} | tail -5; exit 1 ;;
  esac
  if kubectl -n {NS} logs deploy/{SVC} --tail=20 2>/dev/null | grep -qi 'permission denied'; then echo "PERMISSION"; exit 3; fi
  sleep 5
done
echo "STOP: the ChartMuseum pod did not become ready in 5 minutes"; kubectl -n {NS} get pods -l app={SVC}; exit 1"""

_FSGROUP = f"""set -eu
U=$(kubectl -n {NS} exec deploy/{SVC} -- id -u 2>/dev/null || kubectl -n {NS} run cm-uid --rm -i --restart=Never --image={IMAGE} --command -- id -u 2>/dev/null | head -1)
echo "permission denied on /charts: the container's UID is $U, set as fsGroup"
kubectl -n {NS} patch deploy {SVC} --type=merge -p "{{\\"spec\\":{{\\"template\\":{{\\"spec\\":{{\\"securityContext\\":{{\\"fsGroup\\":$U}}}}}}}}}}\""""

_PVC = f"""for i in $(seq 1 24); do
  P=$(kubectl -n {NS} get pvc chartmuseum-charts -o jsonpath='{{.status.phase}}')
  [ "$P" = Bound ] && {{ echo "PVC Bound"; exit 0; }}
  sleep 5
done
echo "STOP: the PVC stays $P"; kubectl -n {NS} describe pvc chartmuseum-charts | tail -6; exit 1"""


# the classes the SMO's install uses, in order (the SMO team's rule); one of them becomes the default when none is
SMO_CLASSES = ("smo-storage", "microk8s-hostpath", "openebs-hostpath")


def apply_cmd() -> str:
    """Step 1: the cluster needs a default storage class (the volume asks for none by name). None marked default: the class
    the SMO uses is made the default (smo-storage, microk8s-hostpath on MicroK8s, openebs-hostpath), else the only/first one."""
    man = base64.b64encode(MANIFEST.encode()).decode()
    return (
        "set -eu; kubectl get storageclass; "
        "D=$(kubectl get storageclass -o jsonpath='{range .items[*]}{.metadata.annotations.storageclass\\.kubernetes\\.io/"
        "is-default-class}{.metadata.annotations.storageclass\\.beta\\.kubernetes\\.io/is-default-class}{\"\\n\"}{end}' "
        "| grep -c true || true); "
        'if [ "$D" = 0 ]; then SC=""; for c in ' + " ".join(SMO_CLASSES) + '; do '
        'kubectl get storageclass "$c" >/dev/null 2>&1 && { SC=$c; break; }; done; '
        '[ -n "$SC" ] || SC=$(kubectl get storageclass -o jsonpath=\'{.items[0].metadata.name}\'); '
        '[ -n "$SC" ] || { echo "STOP: no storage class on this cluster"; exit 1; }; '
        'kubectl patch storageclass "$SC" -p \'{"metadata":{"annotations":{"storageclass.kubernetes.io/is-default-class":"true"}}}\'; '
        'echo "storage class $SC is now the cluster default (none was)"; '
        'else echo "storage class used: the cluster default"; fi; '
        f"echo {man} | base64 -d | grep -vx __SC__ | kubectl apply -f -"
    )


# Step 2: the participant's allowed list — one entry appended under helm.repos, with the indentation of the existing ones
EDIT_PY = r'''
import json, re, subprocess, sys
URL, KEY = sys.argv[1], sys.argv[2]
cm = json.loads(subprocess.check_output(["kubectl", "-n", sys.argv[3], "get", "cm", sys.argv[4], "-o", "json"]))
text = (cm.get("data") or {}).get(KEY)
if text is None:
    print(f"STOP: the ConfigMap has no key {KEY}"); sys.exit(1)
if URL in text:
    print("already allowed: " + URL); sys.exit(10)
lines = text.split("\n")
hi = next((i for i, l in enumerate(lines) if re.match(r"^\s*helm:\s*$", l)), None)
ri = next((i for i in range(hi + 1, len(lines)) if re.match(r"^\s*repos:\s*$", lines[i])), None) if hi is not None else None
if ri is None:
    print("STOP: no helm.repos list in the participant's settings"); sys.exit(1)
rind = len(lines[ri]) - len(lines[ri].lstrip())
end, iind, cind = ri + 1, None, None
for j in range(ri + 1, len(lines)):
    l = lines[j]
    if not l.strip():
        continue
    ind = len(l) - len(l.lstrip())
    if ind < rind or (ind == rind and not l.lstrip().startswith("-")):
        break
    if l.lstrip().startswith("- ") and iind is None:
        iind = ind
    elif iind is not None and cind is None and not l.lstrip().startswith("-"):
        cind = ind
    end = j + 1
if iind is None:
    print("STOP: helm.repos has no entries to match"); sys.exit(1)
cind = cind if cind is not None else iind + 2
print("before: " + " | ".join(lines[ri + 1:end]))
lines[end:end] = [" " * iind + "- address: " + URL, " " * cind + "repoName: chartmuseum"]
cm["data"][KEY] = "\n".join(lines)
open("/tmp/tossi-ppnt-cm.json", "w").write(json.dumps(cm))
print("after:  " + " | ".join(lines[ri + 1:end + 2]))
'''


def allow_cmd() -> str:
    return (f"set -u; python3 -c {shlex.quote(EDIT_PY)} {shlex.quote(URL)} {shlex.quote(PPNT_KEY)} {PPNT_NS} {PPNT_CM}; rc=$?; "
            'if [ $rc = 10 ]; then exit 0; fi; [ $rc = 0 ] || exit $rc; '
            f"kubectl replace -f /tmp/tossi-ppnt-cm.json && rm -f /tmp/tossi-ppnt-cm.json && "
            f"kubectl -n {PPNT_NS} rollout restart deployment -l {PPNT_LABEL} && "
            f"for d in $(kubectl -n {PPNT_NS} get deploy -l {PPNT_LABEL} -o name); do kubectl -n {PPNT_NS} rollout status $d --timeout=300s; done; "
            f"echo {shlex.quote(HELM_NOTE)}")


def unms_cmd() -> str:
    """Step 3: UNMS in-cluster (cluster DNS): CHARTMUSEUM_URL stays unset; CHART_REPO_ADDRESS is (or defaults to) URL."""
    return (f"E=$(kubectl -n {UNMS_NS} get deploy {UNMS_DEPLOY} -o jsonpath='{{range .spec.template.spec.containers[0].env[*]}}"
            f"{{.name}}={{.value}} {{end}}' 2>/dev/null); "
            'echo "UNMS env: CHARTMUSEUM_URL=$(echo "$E" | tr " " "\\n" | grep ^CHARTMUSEUM_URL= | cut -d= -f2- || true) '
            'CHART_REPO_ADDRESS=$(echo "$E" | tr " " "\\n" | grep ^CHART_REPO_ADDRESS= | cut -d= -f2- || true)"; '
            f'echo "UNMS runs in the cluster with cluster DNS: CHARTMUSEUM_URL left unset (its default {URL}); '
            f'CHART_REPO_ADDRESS {URL} (its default)"')


def checks_cmds(chart: bytes, unms: bool) -> list[tuple[str, str]]:
    """Step 4, checks 1-4, each printing its output into the job log."""
    b64 = base64.b64encode(chart).decode()
    c1 = f"kubectl -n {NS} get pvc,pod,svc -l app={SVC}; kubectl -n {NS} get pvc chartmuseum-charts"
    c2 = (f"kubectl -n {NS} delete pod cm-check --ignore-not-found >/dev/null 2>&1; "
          f"kubectl -n {NS} run cm-check --rm -i --restart=Never --image={CURL_IMAGE} --command -- sh -c "
          + shlex.quote(f"curl -s {URL}/health; echo; curl -s {URL}/index.yaml | head -2") + " 2>&1 | grep -v 'pod \"cm-check\" deleted'")
    js = ("let b=[];process.stdin.on('data',d=>b.push(d)).on('end',async()=>{const body=Buffer.concat(b);"
          f"const U=process.env.CHARTMUSEUM_URL||'{URL}';console.log('upload to',U);"
          "for(let i=1;i<=2;i++){const r=await fetch(U+'/api/charts',{method:'POST',body});console.log('POST',i,r.status,await r.text());}"
          f"const g=await fetch(U+'/api/charts/{TEST_CHART}');console.log('GET',g.status,(await g.text()).slice(0,300));"
          f"const d=await fetch(U+'/api/charts/{TEST_CHART}/{TEST_VERSION}',{{method:'DELETE'}});console.log('DELETE',d.status,await d.text());}});")
    if unms:
        c3 = f"echo {b64} | base64 -d | kubectl -n {UNMS_NS} exec -i deploy/{UNMS_DEPLOY} -- node -e {shlex.quote(js)}"
    else:
        sh_ = (f"cat > /tmp/c.tgz; for i in 1 2; do curl -s --data-binary @/tmp/c.tgz {URL}/api/charts; echo; done; "
               f"curl -s {URL}/api/charts/{TEST_CHART}; echo; curl -s -X DELETE {URL}/api/charts/{TEST_CHART}/{TEST_VERSION}")
        c3 = (f"echo {b64} | base64 -d | kubectl -n {NS} run cm-up --rm -i --restart=Never --image={CURL_IMAGE} "
              f"--command -- sh -c {shlex.quote(sh_)}")
    c4 = (f"kubectl -n {PPNT_NS} get cm {PPNT_CM} -o yaml | grep chartmuseum.nonrtric; "
          f"kubectl -n {PPNT_NS} get pods -l {PPNT_LABEL}")
    return [("UNMS: check 1, PVC, pod and Service", c1),
            ("UNMS: check 2, health and index from inside the cluster", c2),
            (f"UNMS: check 3, upload test ({TEST_CHART} {TEST_VERSION}) twice, list, clean up", c3),
            ("UNMS: check 4, the participant allows ChartMuseum and runs", c4)]


def verify_steps(st: dict) -> list[tuple[str, str]]:
    """Step 4, checks 1-4 on what is installed now (nothing is changed)."""
    return checks_cmds(test_chart(), st.get("unms", False))


def fix_steps(st: dict) -> list[tuple[str, str]]:
    deploy_wait = (f"sh -c {shlex.quote(_WAIT_POD)}; rc=$?; if [ $rc = 3 ]; then sh -c {shlex.quote(_FSGROUP)} && "
                   f"sh -c {shlex.quote(_WAIT_POD)}; rc=$?; fi; exit $rc")
    return ([("UNMS: ChartMuseum storage class, volume, Deployment and Service", apply_cmd()),
             ("UNMS: ChartMuseum pod ready (image pulled, /charts writable)", deploy_wait),
             ("UNMS: ChartMuseum volume bound", _PVC),
             ("UNMS: the ACM Kubernetes participant allows ChartMuseum (participant restarted)", allow_cmd()),
             ("UNMS: its ChartMuseum address", unms_cmd())]
            + checks_cmds(test_chart(), st.get("unms", False)))


def prereq_steps(st: dict) -> tuple[str, list[tuple[str, str]]]:
    """ChartMuseum as a prerequisite of rApp onboarding (installed by the SMO and UNMS deploys, no button):
    -> (note, steps). Ready: no steps. Blocked (no Non-RT RIC / participant yet): no steps, the note says why."""
    s = status(st)
    if s["state"] == "ready":
        return "ChartMuseum (prerequisite of rApp onboarding) is ready", []
    if s["blocked"]:
        return f"ChartMuseum (prerequisite) cannot be installed yet: {s['blocked']}", []
    return "ChartMuseum (prerequisite of rApp onboarding): " + "; ".join(s["missing"]), fix_steps(st)
