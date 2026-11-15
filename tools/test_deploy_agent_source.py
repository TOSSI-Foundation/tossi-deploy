# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""The deploy agent comes pinned like an image: the bundle's tarball only when its checksum is release.yaml's, else
the download, checked the same way; another release's deploy agent is never used."""
from __future__ import annotations

import os
import sys

import pytest
import yaml

sys.path.insert(0, os.path.dirname(__file__))
import deploy_agent_source as das  # noqa: E402

RELEASE = """# the release
release:
  version: 1.0.1
  images:
    amf: docker.io/x/amf:1   # a comment
{pin}"""


def _release(tmp_path, pin: str = "", tar: bytes | None = None):
    (tmp_path / "release.yaml").write_text(RELEASE.format(pin=pin))
    if tar is not None:
        (tmp_path / "bundle").mkdir()
        (tmp_path / "bundle" / das.FILE).write_bytes(tar)
    return str(tmp_path)


def _pin(sha: str, url: str = "") -> str:
    return f"  deploy_agent:\n    version: 1.0.1\n    sha256: {sha}\n    url: \"{url}\"\n"


def _sha(data: bytes) -> str:
    import hashlib
    return hashlib.sha256(data).hexdigest()


def test_the_bundles_tarball_is_used_when_its_checksum_is_the_pinned_one(tmp_path):
    root = _release(tmp_path, _pin(_sha(b"agent-1.0.1")), b"agent-1.0.1")
    assert das.choose(root, fetch=lambda u, d: pytest.fail("no download needed")) == f"{root}/bundle/{das.FILE}"


def test_another_releases_tarball_is_never_used(tmp_path):
    root = _release(tmp_path, _pin(_sha(b"agent-1.0.1")), b"agent-1.0.0")
    with pytest.raises(RuntimeError, match="not this release's deploy agent.*no address"):
        das.choose(root, fetch=lambda u, d: pytest.fail("no address: nothing to download"))


def test_it_is_downloaded_when_the_bundle_has_none_and_kept_for_the_next_install(tmp_path):
    root = _release(tmp_path, _pin(_sha(b"agent-1.0.1"), "https://example.org/{version}/" + das.FILE))
    seen = []
    def fetch(url, dest):
        seen.append(url)
        open(dest, "wb").write(b"agent-1.0.1")
    path = das.choose(root, fetch=fetch)
    assert seen == ["https://example.org/1.0.1/" + das.FILE]          # {version} filled in
    assert open(path, "rb").read() == b"agent-1.0.1"
    assert das.choose(root, fetch=lambda u, d: pytest.fail("kept: no second download")) == path


def test_a_download_with_the_wrong_checksum_is_refused_and_leaves_nothing(tmp_path):
    root = _release(tmp_path, _pin(_sha(b"agent-1.0.1"), "https://example.org/a.tgz"), b"agent-1.0.0")
    with pytest.raises(RuntimeError, match="not the one release.yaml pins"):
        das.choose(root, fetch=lambda u, d: open(d, "wb").write(b"tampered"))
    assert open(f"{root}/bundle/{das.FILE}", "rb").read() == b"agent-1.0.0"   # the old file is not replaced
    assert not os.path.exists(f"{root}/bundle/{das.FILE}.part")


def test_a_failed_download_says_why_in_one_line(tmp_path):
    root = _release(tmp_path, _pin(_sha(b"x"), "https://example.org/a.tgz"))
    def fetch(url, dest):
        raise OSError("Name or service not known")
    with pytest.raises(RuntimeError, match="is not here, and downloading it from https://example.org/a.tgz failed: "
                                           "Name or service not known"):
        das.choose(root, fetch=fetch)


def test_a_release_from_before_the_pin_uses_its_bundle_as_before(tmp_path):
    root = _release(tmp_path, "", b"any-agent")
    assert das.choose(root) == f"{root}/bundle/{das.FILE}"


def test_pin_writes_the_version_and_checksum_and_keeps_the_rest(tmp_path):
    (tmp_path / "agent.tgz").write_bytes(b"agent-2")
    root = _release(tmp_path, _pin("0" * 64, "https://example.org/{version}/a.tgz"))
    das.pin(f"{root}/release.yaml", "2.0", str(tmp_path / "agent.tgz"))
    text = open(f"{root}/release.yaml").read()
    rel = yaml.safe_load(text)["release"]
    assert rel["deploy_agent"] == {"version": "2.0", "sha256": _sha(b"agent-2"),
                                   "url": "https://example.org/{version}/a.tgz"}
    assert "# a comment" in text and "# the release" in text and rel["images"]["amf"] == "docker.io/x/amf:1"


def test_pin_adds_the_block_to_a_release_that_has_none(tmp_path):
    (tmp_path / "agent.tgz").write_bytes(b"agent-2")
    root = _release(tmp_path)
    das.pin(f"{root}/release.yaml", "2.0", str(tmp_path / "agent.tgz"))
    rel = yaml.safe_load(open(f"{root}/release.yaml"))["release"]
    assert rel["deploy_agent"]["sha256"] == _sha(b"agent-2") and rel["images"]["amf"] == "docker.io/x/amf:1"
