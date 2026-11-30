"""tossi-switch (Q137a): agents on and off without any agent running; the core deploy agent included."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "files"))
import tossi_switch as sw  # noqa: E402

DEPLOYS = {"items": [
    {"kind": "Deployment", "metadata": {"name": "cu-agent", "annotations": {sw.FLEET: "x"}}, "spec": {"replicas": 1}, "status": {"readyReplicas": 1}},
    {"kind": "Deployment", "metadata": {"name": "master-agent"}, "spec": {"replicas": 1}, "status": {}},
    {"kind": "Pod", "metadata": {"name": "master-agent-5f-abc"}, "status": {"containerStatuses": [{"state": {"waiting": {"reason": "CrashLoopBackOff"}}}]}},
]}
NMS = {"items": [{"kind": "Deployment", "metadata": {"name": "ran-agents"}, "spec": {"replicas": 0}, "status": {}},
                 {"kind": "Deployment", "metadata": {"name": "nms"}, "spec": {"replicas": 1}, "status": {"readyReplicas": 1}}]}
UNITS = "tossi-deploy.service loaded active running X\ntossi-ran-deploy.service loaded inactive dead Y\ntossi-upf-net.service loaded active exited Z\n"


def fake(calls):
    def run(argv, timeout=30):
        calls.append(argv)
        if "get" in argv:
            return 0, json.dumps(NMS if "tossi-nms" in argv else DEPLOYS)
        if argv[:2] == ["systemctl", "list-units"]:
            return 0, UNITS
        return 0, "done"
    return run


def test_listing_has_services_agents_and_the_ran_layer_agents_only(monkeypatch):
    monkeypatch.setattr(sw, "_run", fake([]))
    out = sw.listing()
    names = [a["name"] for a in out["agents"]]
    assert names == ["tossi-anaf/cu-agent", "tossi-anaf/master-agent", "tossi-nms/ran-agents"]   # not the NMS itself
    m = next(a for a in out["agents"] if a["name"] == "tossi-anaf/master-agent")
    assert m["state"] == "starting" and m["why"] == "CrashLoopBackOff"
    assert next(a for a in out["agents"] if a["name"].endswith("cu-agent"))["fleet"] is True
    assert [(s["name"], s["on"]) for s in out["services"]] == [("tossi-deploy.service", True), ("tossi-ran-deploy.service", False)]


def test_the_core_deploy_agent_is_switched_like_any_other(monkeypatch):
    calls = []
    monkeypatch.setattr(sw, "_run", fake(calls))
    assert sw.act("tossi-deploy.service", "stop")[0] == 200 and calls[-1] == ["systemctl", "disable", "--now", "tossi-deploy.service"]
    assert sw.act("tossi-ran-deploy.service", "start")[0] == 200 and calls[-1] == ["systemctl", "enable", "--now", "tossi-ran-deploy.service"]


def test_agents_scale_and_a_running_one_is_never_touched_by_start(monkeypatch):
    calls = []
    monkeypatch.setattr(sw, "_run", fake(calls))
    code, body = sw.act("tossi-anaf/cu-agent", "start")
    assert code == 200 and body["changed"] is False
    code, body = sw.act("tossi-anaf/cu-agent", "stop")
    assert code == 200 and calls[-1][-1] == "--replicas=0" and "fleet" in body["note"]
    assert sw.act("tossi-nms/ran-agents", "start")[0] == 200 and calls[-1][-1] == "--replicas=1"


def test_only_tossi_things_are_switched(monkeypatch):
    monkeypatch.setattr(sw, "_run", fake([]))
    assert sw.act("sshd.service", "stop")[0] == 400
    assert sw.act("kube-system/coredns", "stop")[0] == 404          # a namespace it does not switch
    assert sw.act("tossi-nms/nms", "stop")[0] == 404                # the NMS itself: not switched here
    assert sw.act("tossi-deploy.service", "delete")[0] == 400


def test_the_upf_host_network_is_never_offered(monkeypatch):
    monkeypatch.setattr(sw, "_run", fake([]))
    assert "tossi-upf-net.service" not in [s["name"] for s in sw.listing()["services"]]
    assert sw.act("tossi-upf-net.service", "stop")[0] == 404
