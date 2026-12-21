#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""The deploy agent of this release, for ./tossi install (operator 2026-11-14: "a user clones the release and runs
it; everything the release needs is pinned in release.yaml").

The deploy agent is plain Python on the host (it installs Kubernetes, so it cannot be a container image). release.yaml
pins it like an image:

  release:
    deploy_agent:
      version: 1.0-20261114-0640            # TOSSI ANAF's version (the agents' image has the same tag)
      sha256: <the tarball's checksum>
      url: ""                               # where to download it; {version} is filled in; empty: the bundle only

  choose <release folder>   prints the tarball to unpack: bundle/tossi-deploy-agent.tar.gz when its checksum is the
                            pinned one, else the download from url (checked the same way, then kept in bundle/).
                            A tarball of another release is never used.
  pin <release.yaml> <version> <tarball>
                            writes the version and the tarball's checksum into release.yaml (deploy/bundle.sh, when
                            it makes the tarball); the rest of the file, its comments too, stays as it is.
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import urllib.request

import yaml

FILE = "tossi-deploy-agent.tar.gz"


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def pinned(root: str) -> dict:
    """release.yaml's deploy_agent pin ({} for a release from before the pin)."""
    with open(os.path.join(root, "release.yaml")) as f:
        rel = (yaml.safe_load(f) or {}).get("release") or {}
    return rel.get("deploy_agent") or {}


def _download(url: str, dest: str) -> None:
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as out:
        while True:
            block = r.read(1 << 20)
            if not block:
                return
            out.write(block)


def choose(root: str, fetch=_download) -> str:
    """The tarball of this release's deploy agent; RuntimeError says why there is none."""
    pin = pinned(root)
    want = str(pin.get("sha256") or "").lower()
    local = os.path.join(root, "bundle", FILE)
    if os.path.isfile(local):
        if not want or sha256(local) == want:          # a release from before the pin: its bundle, as before
            return local
        why = f"bundle/{FILE} is not this release's deploy agent (its checksum differs from release.yaml's)"
    else:
        why = f"bundle/{FILE} is not here"
    url = str(pin.get("url") or "").replace("{version}", str(pin.get("version") or ""))
    if not url:
        raise RuntimeError(f"{why}, and release.yaml gives no address to download it from (release.deploy_agent.url)")
    if not want:
        raise RuntimeError(f"{why}; release.yaml gives no checksum for the download (release.deploy_agent.sha256)")
    os.makedirs(os.path.dirname(local), exist_ok=True)
    part = local + ".part"
    try:
        fetch(url, part)
        got = sha256(part)
        if got != want:
            raise RuntimeError(f"the deploy agent downloaded from {url} is not the one release.yaml pins "
                               f"(checksum {got[:12]}..., pinned {want[:12]}...): not used")
        os.replace(part, local)                        # kept: the next install needs no download
    except RuntimeError:
        raise
    except Exception as e:  # noqa: BLE001 — the network, the address: said in one line
        raise RuntimeError(f"{why}, and downloading it from {url} failed: {e}") from None
    finally:
        if os.path.exists(part):
            os.remove(part)
    return local


def pin(release_yaml: str, version: str, tarball: str) -> None:
    """Write the deploy agent's version and checksum into release.yaml, keeping every other line. The version is
    quoted: unquoted, YAML reads 2.0 as a number and 1.10 as 1.1."""
    text = open(release_yaml).read()
    digest = sha256(tarball)
    block = re.search(r"(?m)^  deploy_agent:\n((?:    .*\n|\s*#.*\n)*)", text)
    if block:
        body = block.group(1)
        body = re.sub(r"(?m)^(    version: *)\S*", lambda m: m.group(1) + f'"{version}"', body, count=1)
        body = re.sub(r"(?m)^(    sha256: *)\S*", lambda m: m.group(1) + digest, body, count=1)
        text = text[:block.start(1)] + body + text[block.end(1):]
    else:
        text = text.rstrip("\n") + (f"\n  deploy_agent:\n    version: \"{version}\"\n    sha256: {digest}\n"
                                    f"    url: \"\"\n")
    got = (yaml.safe_load(text) or {}).get("release", {}).get("deploy_agent") or {}
    if str(got.get("version")) != version or got.get("sha256") != digest:
        raise RuntimeError("release.yaml's deploy_agent block could not be updated: fix it by hand")
    with open(release_yaml, "w") as f:
        f.write(text)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "choose":
            print(choose(sys.argv[2]))
        elif len(sys.argv) == 5 and sys.argv[1] == "pin":
            pin(sys.argv[2], sys.argv[3], sys.argv[4])
            print(f"release.yaml: deploy agent {sys.argv[3]} pinned")
        else:
            sys.exit(__doc__)
    except RuntimeError as e:
        sys.exit(f"deploy agent: {e}")
