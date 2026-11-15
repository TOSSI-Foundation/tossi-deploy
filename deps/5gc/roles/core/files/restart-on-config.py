#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""restart-on-config.py <namespace> [--dry]

A workload whose configuration (a ConfigMap it mounts or reads) was written after its pods started still runs the old
settings: it is rolled out again. Helm rewrites only the ConfigMaps whose content changed, so this restarts exactly the
network functions whose settings changed, and nothing on a run that changed nothing. Prints "restarted: a, b" (or
"would restart" with --dry), else "nothing runs on old settings". KUBECTL: how to reach the cluster.
"""
import json
import os
import shlex
import subprocess
import sys

ns, dry = sys.argv[1], "--dry" in sys.argv[2:]
kc = shlex.split(os.environ.get("KUBECTL", "kubectl"))


def get(*args):
    return json.loads(subprocess.run([*kc, "-n", ns, "get", *args, "-o", "json"], check=True,
                                     capture_output=True, text=True).stdout)["items"]


written = {c["metadata"]["name"]: max((m.get("time") or "" for m in c["metadata"].get("managedFields") or []),
                                      default=c["metadata"]["creationTimestamp"])
           for c in get("configmaps", "--show-managed-fields")}
pods = get("pods")
stale = []
for w in get("deployments,statefulsets", "-l", "app!=ue"):
    spec = w["spec"]["template"]["spec"]
    cms = {v["configMap"]["name"] for v in spec.get("volumes") or [] if v.get("configMap")}
    for c in (spec.get("containers") or []) + (spec.get("initContainers") or []):
        cms |= {e["configMapRef"]["name"] for e in c.get("envFrom") or [] if e.get("configMapRef")}
        cms |= {e["valueFrom"]["configMapKeyRef"]["name"] for e in c.get("env") or []
                if (e.get("valueFrom") or {}).get("configMapKeyRef")}
    sel = (w["spec"].get("selector") or {}).get("matchLabels") or {}
    starts = [p["status"].get("startTime") for p in pods if sel and all(
        (p["metadata"].get("labels") or {}).get(k) == v for k, v in sel.items()) and p["status"].get("startTime")]
    if starts and any(written.get(c, "") > min(starts) for c in cms):
        stale.append(f"{w['kind'].lower()}/{w['metadata']['name']}")
for w in [] if dry else stale:
    subprocess.run([*kc, "-n", ns, "rollout", "restart", w], check=True, capture_output=True)
names = ", ".join(s.split("/", 1)[1] for s in stale)
print(f"{'would restart' if dry else 'restarted'}: {names}" if stale else "nothing runs on old settings")
