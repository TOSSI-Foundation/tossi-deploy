# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
"""TOSSI Agent Control (Q140): the deploy agents (systemd) on and off, without any agent running; the core deploy agent included."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "files"))
import tossi_agent_control as ac  # noqa: E402

UNITS = ("tossi-deploy.service loaded active running X\ntossi-ran-deploy.service loaded inactive dead Y\n"
         "tossi-upf-net.service loaded active exited Z\ntossi-o1-agent.service loaded failed failed W\n")


# what is installed: the deploy agent's and the RAN's are loaded; the SMO's, turned off here, is not (systemd unloads it)
FILES = ("tossi-deploy.service enabled enabled\ntossi-ran-deploy.service disabled enabled\n"
         "tossi-smo-deploy.service disabled enabled\ntossi-ric-ops.service static -\ntossi-upf-net.service enabled enabled\n")


def fake(calls):
    def run(argv, timeout=30):
        calls.append(argv)
        if argv[:2] == ["systemctl", "list-units"]:
            return 0, UNITS
        if argv[:2] == ["systemctl", "list-unit-files"]:
            return 0, FILES
        return 0, "done"
    return run


def test_listing_has_the_services_and_never_the_upf_host_network(monkeypatch):
    monkeypatch.setattr(ac, "_run", fake([]))
    out = ac.listing()
    assert [(s["name"], s["on"], s["state"]) for s in out["services"]] == [
        ("tossi-deploy.service", True, "running"), ("tossi-ran-deploy.service", False, "off"), ("tossi-o1-agent.service", False, "failed"),
        ("tossi-smo-deploy.service", False, "off")]                 # turned off and unloaded: still listed, off
    assert "agents" not in out                                   # the TOSSI Agents (Kubernetes) are the NMS\'s own


def test_the_core_deploy_agent_is_switched_like_any_other(monkeypatch):
    calls = []
    monkeypatch.setattr(ac, "_run", fake(calls))
    assert ac.act("tossi-deploy.service", "stop")[0] == 200 and calls[-1] == ["systemctl", "disable", "--now", "tossi-deploy.service"]
    assert ac.act("tossi-ran-deploy.service", "start")[0] == 200 and calls[-1] == ["systemctl", "enable", "--now", "tossi-ran-deploy.service"]
    assert ac.act("tossi-deploy.service", "start")[1]["changed"] is False


def test_only_tossi_services_are_switched(monkeypatch):
    monkeypatch.setattr(ac, "_run", fake([]))
    assert ac.act("sshd.service", "stop")[0] == 400
    assert ac.act("tossi-anaf/cu-agent", "stop")[0] == 400              # a Kubernetes agent: the NMS does it
    assert ac.act("tossi-upf-net.service", "stop")[0] == 404
    assert ac.act("tossi-deploy.service", "delete")[0] == 400


def test_a_service_turned_off_and_unloaded_is_turned_on_again(monkeypatch):
    """Operator 2026-12-05: the core deploy agent turned off in the NMS showed "not installed" and could not be turned on."""
    calls = []
    monkeypatch.setattr(ac, "_run", fake(calls))
    assert ac.act("tossi-smo-deploy.service", "start")[0] == 200
    assert calls[-1] == ["systemctl", "enable", "--now", "tossi-smo-deploy.service"]
