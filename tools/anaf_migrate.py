#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""An install from before the rename (TOSSI ANAF -> TOSSI ANAF, 2026-11-26) moved to the new names, nothing lost. Every step is
idempotent: on a new server, or a second time, it does nothing.

  host      (root, from ./tossi before its secrets step) the agents' state folder /var/lib/tossi-an -> /var/lib/tossi-anaf
            (their memory, cases, vector store, embedding cache: one rename on the same disk; the old path is left as a link
            to the new one until the old agents are gone), and the token keys TOSSIAN_* -> TOSSIANAF_* in /etc/tossi/secrets.env
            (values kept; the file is never printed)
  k8s       (from the agents' play, before it applies them) every Secret and ConfigMap of namespace tossi-an copied to
            tossi-anaf under its new name, its keys renamed (TOSSIAN_X -> TOSSIANAF_X); one already there is never overwritten
  cleanup   (from the agents' play, once the new master runs) namespaces tossi-an and tossi-an-access removed, and the link at
            the old state path
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

OLD_NS, NEW_NS = "tossi-an", "tossi-anaf"
OLD_ACCESS = "tossi-an-access"
OLD_STATE, NEW_STATE = "/var/lib/tossi-an", "/var/lib/tossi-anaf"
SECRETS = "/etc/tossi/secrets.env"
KUBECTL = ["kubectl", "--kubeconfig", "/etc/kubernetes/admin.conf"]
SKIP_TYPES = ("kubernetes.io/service-account-token", "helm.sh/release.v1")


def new_name(s: str) -> str:
    """An object name or key under the new names (tossi-an-x -> tossi-anaf-x, TOSSIAN_X -> TOSSIANAF_X)."""
    s = re.sub(r"tossi-an(?![A-Za-z0-9])", "tossi-anaf", s)
    s = re.sub(r"^orchestration-center-conf$", "tossi-anaf-orchestration-conf", s)   # the centers renamed with it
    return re.sub(r"TOSSIAN(?!AF)(?![a-z])", "TOSSIANAF", s)


# ---- host ---------------------------------------------------------------------------------------------------------------
def move_state(old: str = OLD_STATE, new: str = NEW_STATE) -> str:
    if os.path.islink(old) or not os.path.isdir(old):
        return "state folder: nothing to move"
    if os.path.exists(new):
        return f"state folder: both {old} and {new} exist, left as they are (nothing is merged)"
    os.rename(old, new)                     # the same disk: instant, and open files of running agents stay valid
    os.symlink(new, old)                    # the old agents keep working until the new ones replace them
    return f"state folder: {old} -> {new}"


def rename_keys(text: str) -> tuple[str, int]:
    """TOSSIAN_X=v lines -> TOSSIANAF_X=v, unless TOSSIANAF_X is already set (that one wins, the old line goes)."""
    lines = text.splitlines()
    have = {ln.split("=", 1)[0] for ln in lines if "=" in ln}
    out, n = [], 0
    for ln in lines:
        k, eq, v = ln.partition("=")
        if eq and re.fullmatch(r"TOSSIAN_[A-Z0-9_]+", k):
            n += 1
            nk = new_name(k)
            if nk not in have:
                out.append(f"{nk}={v}")
            continue
        out.append(ln)
    return "\n".join(out) + ("\n" if text.endswith("\n") or out else ""), n


def migrate_secrets(path: str = SECRETS) -> str:
    try:
        text = open(path).read()
    except OSError:
        return "secrets: no file yet"
    new, n = rename_keys(text)
    if not n:
        return "secrets: nothing to rename"
    old_umask = os.umask(0o077)
    try:
        with open(path + ".pre-anaf", "w") as fh:
            fh.write(text)
        tmp = path + ".anaf-tmp"
        with open(tmp, "w") as fh:
            fh.write(new)
        os.replace(tmp, path)
    finally:
        os.umask(old_umask)
    return f"secrets: {n} key(s) renamed (values kept; the old file is {path}.pre-anaf)"


# ---- kubernetes ---------------------------------------------------------------------------------------------------------
def kubectl(args: list[str], stdin: str | None = None) -> tuple[int, str]:
    p = subprocess.run(KUBECTL + args, input=stdin, capture_output=True, text=True)
    return p.returncode, p.stdout


def copies(items: list[dict], have: set[str], kind: str) -> list[dict]:
    """The objects of the old namespace as they go into the new one: new name, keys renamed, never one the new namespace has."""
    out = []
    for o in items:
        md = o.get("metadata") or {}
        name = md.get("name", "")
        if o.get("type") in SKIP_TYPES or name == "kube-root-ca.crt" or name.startswith("default-token"):
            continue
        nn = new_name(name)
        if nn in have:
            continue
        doc = {"apiVersion": "v1", "kind": kind, "metadata": {"name": nn, "namespace": NEW_NS,
               "labels": {k: new_name(v) for k, v in (md.get("labels") or {}).items()}}}
        if kind == "Secret":
            doc["type"] = o.get("type", "Opaque")
        for field in ("data", "stringData", "binaryData"):
            if o.get(field):
                doc[field] = {new_name(k): v for k, v in o[field].items()}
        out.append(doc)
    return out


def copy_namespace() -> str:
    rc, _ = kubectl(["get", "ns", OLD_NS, "-o", "name"])
    if rc:
        return f"namespace {OLD_NS}: none, nothing to copy"
    rc, yml = kubectl(["create", "ns", NEW_NS, "--dry-run=client", "-o", "yaml"])
    kubectl(["apply", "-f", "-"], yml)
    done = []
    for kind, res in (("Secret", "secret"), ("ConfigMap", "configmap")):
        rc, old = kubectl(["-n", OLD_NS, "get", res, "-o", "json"])
        rc2, new = kubectl(["-n", NEW_NS, "get", res, "-o", "json"])
        if rc or rc2:
            return f"!! the {res}s of {OLD_NS} or {NEW_NS} could not be read"
        have = {x["metadata"]["name"] for x in json.loads(new).get("items") or []}
        for doc in copies(json.loads(old).get("items") or [], have, kind):
            if kubectl(["apply", "-f", "-"], json.dumps(doc))[0] == 0:
                done.append(f"{res}/{doc['metadata']['name']}")
    return (f"namespace {NEW_NS}: {len(done)} object(s) copied from {OLD_NS}" + (f" ({', '.join(done)})" if done else "")
            + "; " + stop_old())


def stop_old() -> str:
    """Before the new agents are applied: the old ones stopped (two masters would act on one network) and the old namespace's
    fixed ports given back (a NodePort is the cluster's, not a namespace's: the new Service could not take it). The old
    namespace itself stays until cleanup, so its agents can be started again if the install stops here."""
    rc, out = kubectl(["-n", OLD_NS, "get", "svc", "-o", "json"])
    freed = []
    for sv in (json.loads(out).get("items") or []) if rc == 0 and out.strip() else []:
        if (sv.get("spec") or {}).get("type") in ("NodePort", "LoadBalancer"):
            name = sv["metadata"]["name"]
            if kubectl(["-n", OLD_NS, "delete", "svc", name, "--wait=true"])[0] == 0:
                freed.append(name)
    kubectl(["-n", OLD_NS, "scale", "deploy", "--all", "--replicas=0"])
    return f"old agents stopped, ports freed: {', '.join(freed) or 'none'}"



def units_naming(path: str, folder: str = "/etc/systemd/system") -> list[str]:
    out = []
    for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        fp = os.path.join(folder, f)
        try:
            if os.path.isfile(fp) and re.search(re.escape(path) + r"(?![A-Za-z0-9])", open(fp).read()):
                out.append(f)
        except OSError:
            continue
    return out


def cleanup() -> str:
    rc, out = kubectl(["-n", NEW_NS, "get", "deploy", "master-agent", "-o", "json"])
    ready = rc == 0 and (json.loads(out).get("status") or {}).get("readyReplicas", 0) >= 1
    if not ready:
        return f"cleanup: the master in {NEW_NS} is not ready, {OLD_NS} kept"
    gone = []
    for ns in (OLD_NS, OLD_ACCESS):
        if kubectl(["get", "ns", ns, "-o", "name"])[0] == 0:
            kubectl(["delete", "ns", ns, "--wait=false"])
            gone.append(ns)
    # the link goes only when no service of this server still names the old path (the SMO and RIC agents read their SSH keys
    # there until their own plays write their units again)
    if os.path.islink(OLD_STATE) and os.path.realpath(OLD_STATE) == os.path.realpath(NEW_STATE) and not units_naming(OLD_STATE):
        os.unlink(OLD_STATE)
        gone.append(OLD_STATE + " (link)")
    return "cleanup: " + (", ".join(gone) + " removed" if gone else "nothing left of the old names")


def main(argv: list[str]) -> int:
    step = argv[1] if len(argv) > 1 else ""
    if step == "host":
        print(move_state())
        print(migrate_secrets())
    elif step == "k8s":
        print(copy_namespace())
    elif step == "cleanup":
        print(cleanup())
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
