# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""Tests of hand_run_mcx.py: python3 -m pytest deps/mcx/files"""
import hand_run_mcx as h

CFG = {"configuration": {
    "clientAccess": {"certFile": "certs/server.pem", "keyFile": "certs/server.key"},
    "idms": {"signingKeyFile": "/srv/mcx/certs/idms-signing.key", "usersFile": "/srv/mcx/users.yaml"},
    "groupsFile": "/srv/mcx/groups.yaml",
    "mcdata": {"filesDir": "/srv/mcx-data/files"}}}


def test_the_cfg_flag_in_every_spelling():
    assert h.cfg_arg(["-cfg", "a.yaml"]) == "a.yaml"
    assert h.cfg_arg(["--cfg=b.yaml"]) == "b.yaml"
    assert h.cfg_arg(["-v", "-cfg", "c.yaml"]) == "c.yaml"
    assert h.cfg_arg([]) == h.DEFAULT_CFG


def test_paths_come_from_its_configuration_relative_to_its_working_directory():
    p = h.plan(CFG, "/srv/mcx", exists=lambda _: True)
    assert p["problems"] == []
    assert p["certs"] == {"ca.pem": "/srv/mcx/certs/ca.pem", "ca.key": "/srv/mcx/certs/ca.key",
                          "server.pem": "/srv/mcx/certs/server.pem", "server.key": "/srv/mcx/certs/server.key",
                          "idms-signing.key": "/srv/mcx/certs/idms-signing.key"}
    assert (p["users"], p["refresh"]) == ("/srv/mcx/users.yaml", "/srv/mcx/idms-refresh.json")
    assert (p["groups"], p["files"]) == ("/srv/mcx/groups.yaml", "/srv/mcx-data/files")


def test_an_incomplete_ca_is_a_problem_never_a_half_take_over():
    p = h.plan(CFG, "/srv/mcx", exists=lambda path: not path.endswith("ca.key"))
    assert p["problems"] and "ca.key" in p["problems"][0]


def test_what_it_does_not_have_is_left_out():
    p = h.plan(CFG, "/srv/mcx", exists=lambda path: "groups" not in path and "files" not in path
               and "refresh" not in path)
    assert (p["groups"], p["files"], p["refresh"]) == (None, None, None)
    assert h.plan({"configuration": {}}, "/", exists=lambda _: True)["problems"]
