#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""
A StatefulSet's rolling update (OrderedReady) replaces a pod only once that pod is Ready: one that never gets there —
a crash loop, an OOM kill — keeps its OLD spec for ever, and the fix the new spec carries never reaches it (live
2026-10-29: the UPF kept its 2Gi memory limit through two deploys that raised it to 4Gi and 8Gi). Such a pod is deleted
here, so the StatefulSet makes it again from its current spec. A Ready pod is left to the rollout.

Usage: replace-stuck-pods.py <namespace>      (KUBECTL: how to run kubectl on this server)
"""
import json
import os
import shlex
import subprocess
import sys

ns = sys.argv[1]
kubectl = shlex.split(os.environ.get("KUBECTL", "kubectl"))


def get(kind: str) -> list[dict]:
    out = subprocess.run(kubectl + ["-n", ns, "get", kind, "-o", "json"], check=True, capture_output=True, text=True)
    return json.loads(out.stdout).get("items") or []


want = {s["metadata"]["name"]: (s.get("status") or {}).get("updateRevision") for s in get("statefulsets")}
for pod in get("pods"):
    meta = pod["metadata"]
    owner = next((o["name"] for o in meta.get("ownerReferences") or [] if o.get("kind") == "StatefulSet"), None)
    have = (meta.get("labels") or {}).get("controller-revision-hash")
    ready = all(c.get("ready") for c in (pod.get("status") or {}).get("containerStatuses") or [{}])
    if owner and want.get(owner) and have and have != want[owner] and not ready:
        subprocess.run(kubectl + ["-n", ns, "delete", "pod", meta["name"], "--wait=false"], check=True,
                       capture_output=True)
        print(f"replaced: {meta['name']} ({owner}) ran revision {have}, not {want[owner]}, and was not Ready")
