#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""
fetch_release.py — the release's files that are not in this repository, from Docker Hub (tossi-platform).

A clone of TOSSI-DEPLOY holds the playbooks. What each release adds (the deploy agent and the agents' code: bundle/'s
deploy agent, ran/, smo/, smo-ops/, ric/, o1/, ims/) comes as one image, pinned in release.yaml as `release_files`. This
fetches that image's layers straight from its registry (no Docker needed), checks every layer against its sha256, and
unpacks its release/ folder here, replacing only those parts. .release-files says which image put them: the same image
again is not fetched again.

  python3 tools/fetch_release.py <repo folder> [--force]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.error
import time
import urllib.request

PARTS = ("bundle/tossi-deploy-agent.tar.gz", "ran", "smo", "smo-ops", "ric", "o1", "ims")
STAMP = ".release-files"
ACCEPT = ", ".join(("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json"))
ARCH = {"x86_64": "amd64", "aarch64": "arm64"}.get(os.uname().machine, "amd64")


def pinned(root: str) -> str:
    """release.yaml's release_files image ('' when it pins none)."""
    with open(os.path.join(root, "release.yaml")) as f:
        m = re.search(r"^\s*release_files:\s*\"?([^\"\s#]+)", f.read(), re.M)
    return m.group(1) if m else ""


def split(ref: str) -> tuple[str, str, str, str]:
    """docker.io/adityagairola23/tossi-platform:1.0.0@sha256:ab.. -> (registry, repository, tag, digest)."""
    ref, _, digest = ref.partition("@")
    name, _, tag = ref.rpartition(":")
    host, _, repo = name.partition("/")
    if host in ("docker.io", "index.docker.io", "registry-1.docker.io"):
        return "registry-1.docker.io", repo, tag, digest
    return host, repo, tag, digest


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):        # a blob's redirect goes to a CDN that must not get the registry token
        return None


def _open(url: str, headers: dict, follow: bool = True):
    req = urllib.request.Request(url, headers=headers)
    if follow:
        return urllib.request.urlopen(req, timeout=60)
    try:
        return urllib.request.build_opener(_NoRedirect).open(req, timeout=60)
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
            return urllib.request.urlopen(e.headers["Location"], timeout=60)
        raise


def token(registry: str, repo: str) -> dict:
    if registry != "registry-1.docker.io":
        return {}
    url = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
    with _open(url, {}) as r:
        return {"Authorization": f"Bearer {json.load(r)['token']}"}


def manifest(registry: str, repo: str, ref: str, auth: dict, digest: str = "") -> dict:
    """The image's manifest; with a digest (release.yaml pins one) its bytes must have exactly that sha256: the same
    tag pushed again later can never give other files than the ones this release names."""
    with _open(f"https://{registry}/v2/{repo}/manifests/{digest or ref}", {**auth, "Accept": ACCEPT}) as r:
        raw = r.read()
    if digest and "sha256:" + hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"the image's manifest is not {digest[:19]}... (release.yaml's pin)")
    m = json.loads(raw)
    if "manifests" in m:                         # an index: this machine's image, not a build attestation
        mine = [x for x in m["manifests"]
                if (x.get("platform") or {}).get("os") == "linux"
                and (x.get("platform") or {}).get("architecture") in (ARCH, "unknown")
                and (x.get("annotations") or {}).get("vnd.docker.reference.type") != "attestation-manifest"]
        mine = [x for x in mine if x["platform"]["architecture"] == ARCH] or mine or m["manifests"]
        return manifest(registry, repo, mine[0]["digest"], auth, mine[0]["digest"])   # checked the same way
    return m


def blob(registry: str, repo: str, digest: str, auth: dict, path: str) -> None:
    """One layer into path, its sha256 checked."""
    algo, _, want = digest.partition(":")
    h = hashlib.sha256()
    with _open(f"https://{registry}/v2/{repo}/blobs/{digest}", auth, follow=False) as r, open(path, "wb") as f:
        while chunk := r.read(1 << 20):
            h.update(chunk)
            f.write(chunk)
    if algo != "sha256" or h.hexdigest() != want:
        raise ValueError(f"layer {digest[:19]} does not match its checksum")


def unpack(path: str, dest: str) -> None:
    """A layer's release/ files into dest; a path that would leave dest is refused."""
    top = os.path.realpath(dest)
    with tarfile.open(path) as t:
        for m in t.getmembers():
            name = m.name.lstrip("./")
            if not name.startswith("release/") or os.path.basename(name).startswith(".wh."):
                continue
            target = os.path.realpath(os.path.join(dest, name))
            if not target.startswith(top + os.sep) or m.issym() or m.islnk() or m.isdev():
                if m.issym() or m.islnk():
                    continue                     # links are not part of a release's files
                raise ValueError(f"refused: {m.name}")
            m.name = name
            try:
                t.extract(m, dest, filter="data")    # Python's own safe-extract rules, where it has them
            except TypeError:
                t.extract(m, dest)


def main(argv: list[str]) -> int:
    root = os.path.abspath(argv[1] if len(argv) > 1 else ".")
    force = "--force" in argv
    ref = pinned(root)
    if not ref:
        print("  Release files: none pinned, the files here are used as they are")
        return 0
    shown = ref.split("@")[0].rsplit("/", 1)[-1]          # tossi-platform:1.0.0 (the digest is for checking, not for reading)
    stamp = os.path.join(root, STAMP)
    have = open(stamp).read().strip() if os.path.exists(stamp) else ""
    if not force and have == ref and all(os.path.exists(os.path.join(root, p)) for p in PARTS):
        print(f"  Release files ({shown}): already in place")
        return 0
    print(f"  Release files ({shown}) … downloading", flush=True)
    registry, repo, tag, digest = split(ref)
    # three tries: a slow or flaky line (live 2026-12-05 five) never stops the install at its first download; an image
    # that lacks a part fails at once (trying again would not change it)
    for attempt in (1, 2, 3):
        try:
            auth = token(registry, repo)
            layers = manifest(registry, repo, tag, auth, digest)["layers"]
            with tempfile.TemporaryDirectory(dir=root, prefix=".release-") as tmp:
                for i, layer in enumerate(layers):
                    path = os.path.join(tmp, f"layer{i}")
                    blob(registry, repo, layer["digest"], auth, path)
                    unpack(path, tmp)
                    os.unlink(path)
                got = os.path.join(tmp, "release")
                missing = [p for p in PARTS if not os.path.exists(os.path.join(got, p))]
                if missing:
                    raise ValueError(f"the image lacks {', '.join(missing)}")
                for p in PARTS:
                    dest = os.path.join(root, p)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    if os.path.isdir(dest) and not os.path.islink(dest):
                        shutil.rmtree(dest)
                    elif os.path.exists(dest):
                        os.unlink(dest)
                    os.replace(os.path.join(got, p), dest)
            break
        except ValueError as e:
            print(f"  Release files ({shown}): could not be used: {e}", file=sys.stderr)
            return 1
        except (urllib.error.URLError, OSError, KeyError, tarfile.TarError) as e:
            if attempt == 3:
                print(f"  Release files ({shown}): could not be downloaded (three tries): {e}", file=sys.stderr)
                return 1
            print(f"  Release files ({shown}): {type(e).__name__}, trying again in 10 s", flush=True)
            time.sleep(10)
    with open(stamp, "w") as f:
        f.write(ref + "\n")
    print(f"  Release files ({shown}): done")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
