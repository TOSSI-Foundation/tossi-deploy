# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""The move to the ANAF names (anaf_migrate.py): python3 -m pytest tools/test_anaf_migrate.py (or python3 tools/test_anaf_migrate.py)"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anaf_migrate as m  # noqa: E402


def test_names_move_and_others_stay():
    assert m.new_name("tossi-an-tokens") == "tossi-anaf-tokens"
    assert m.new_name("tossi-an-access-192-168-1-11-cu-agent") == "tossi-anaf-access-192-168-1-11-cu-agent"
    assert m.new_name("TOSSIAN_KB_MODE") == "TOSSIANAF_KB_MODE"
    assert m.new_name("tossi-anomaly-core") == "tossi-anomaly-core"
    assert m.new_name("tossi-anaf-tokens") == "tossi-anaf-tokens"            # twice changes nothing
    assert m.new_name("orchestration-center-conf") == "tossi-anaf-orchestration-conf"


def test_token_keys_are_renamed_with_their_values_and_a_new_key_already_set_wins():
    text = "TOSSIAN_AGENT_TOKEN=a1\nTOSSI_DEPLOY_TOKEN=d\nTOSSIAN_OPERATOR_TOKEN=o1\nTOSSIANAF_OPERATOR_TOKEN=o2\n"
    new, n = m.rename_keys(text)
    assert n == 2
    assert new == "TOSSIANAF_AGENT_TOKEN=a1\nTOSSI_DEPLOY_TOKEN=d\nTOSSIANAF_OPERATOR_TOKEN=o2\n"
    assert m.rename_keys(new) == (new, 0)


def test_the_state_folder_moves_once_and_the_old_path_points_to_it():
    with tempfile.TemporaryDirectory() as d:
        old, new = os.path.join(d, "tossi-an"), os.path.join(d, "tossi-anaf")
        os.makedirs(os.path.join(old, "cases"))
        open(os.path.join(old, "vectors.db"), "w").write("v")
        assert "->" in m.move_state(old, new)
        assert open(os.path.join(new, "vectors.db")).read() == "v"
        assert os.path.islink(old) and open(os.path.join(old, "vectors.db")).read() == "v"
        assert m.move_state(old, new) == "state folder: nothing to move"         # a second run: nothing
        os.unlink(old)
        os.makedirs(old)
        assert "left as they are" in m.move_state(old, new)                       # both real: never merged


def test_secrets_file_keeps_a_private_copy_of_the_old_one():
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "secrets.env")
        open(f, "w").write("TOSSIAN_AGENT_TOKEN=a1\n")
        assert "1 key(s) renamed" in m.migrate_secrets(f)
        assert open(f).read() == "TOSSIANAF_AGENT_TOKEN=a1\n"
        assert oct(os.stat(f).st_mode & 0o777) == "0o600"
        assert open(f + ".pre-anaf").read() == "TOSSIAN_AGENT_TOKEN=a1\n"
        assert m.migrate_secrets(f) == "secrets: nothing to rename"


def test_objects_are_copied_under_new_names_with_new_keys_and_never_over_one_there():
    items = [
        {"metadata": {"name": "tossi-an-kb", "labels": {"app.kubernetes.io/part-of": "tossi-an"}}, "type": "Opaque",
         "data": {"TOSSIAN_KB_MODE": "b2Zm"}},
        {"metadata": {"name": "tossi-an-tokens"}, "type": "Opaque", "data": {"x": "eQ=="}},
        {"metadata": {"name": "default-token-abc"}, "type": "kubernetes.io/service-account-token", "data": {"t": "z"}},
        {"metadata": {"name": "sh.helm.release.v1.x.v1"}, "type": "helm.sh/release.v1", "data": {"r": "z"}},
    ]
    got = m.copies(items, {"tossi-anaf-tokens"}, "Secret")
    assert [g["metadata"]["name"] for g in got] == ["tossi-anaf-kb"]
    assert got[0]["data"] == {"TOSSIANAF_KB_MODE": "b2Zm"}
    assert got[0]["metadata"]["namespace"] == "tossi-anaf"
    assert got[0]["metadata"]["labels"] == {"app.kubernetes.io/part-of": "tossi-anaf"}
    cms = m.copies([{"metadata": {"name": "kube-root-ca.crt"}, "data": {}}, {"metadata": {"name": "tossi-an-config"}, "data": {"a": "b"}}],
                   set(), "ConfigMap")
    assert [c["metadata"]["name"] for c in cms] == ["tossi-anaf-config"] and "type" not in cms[0]



def test_a_unit_naming_the_old_path_is_found_and_the_new_path_is_not_the_old():
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "tossi-smo-deploy.service"), "w").write("Environment=TOSSI_SMO_SSH_DIR=/var/lib/tossi-an/ssh\n")
        open(os.path.join(d, "tossi-ric-deploy.service"), "w").write("Environment=TOSSI_RIC_SSH_DIR=/var/lib/tossi-anaf/ssh\n")
        assert m.units_naming("/var/lib/tossi-an", d) == ["tossi-smo-deploy.service"]


def test_the_old_agents_stop_and_their_fixed_ports_are_freed_before_the_new_ones_come():
    import json
    calls = []
    svcs = {"items": [{"metadata": {"name": "master-agent"}, "spec": {"type": "NodePort", "ports": [{"nodePort": 30890}]}},
                      {"metadata": {"name": "registry-center"}, "spec": {"type": "ClusterIP"}}]}
    real = m.kubectl
    m.kubectl = lambda args, stdin=None: (calls.append(args), (0, json.dumps(svcs) if args[-3:] == ["svc", "-o", "json"] else ""))[1]
    try:
        out = m.stop_old()
    finally:
        m.kubectl = real
    assert ["-n", "tossi-an", "delete", "svc", "master-agent", "--wait=true"] in calls          # the NodePort goes
    assert not any("registry-center" in a for a in calls)                                        # an inner Service stays
    assert ["-n", "tossi-an", "scale", "deploy", "--all", "--replicas=0"] in calls               # no two masters
    assert "master-agent" in out


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)
