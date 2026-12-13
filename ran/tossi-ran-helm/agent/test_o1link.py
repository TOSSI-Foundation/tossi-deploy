# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0

"""What the O1 agent gets from this agent (o1link.py): python3 -m pytest agent/test_o1link.py, or python3 agent/test_o1link.py"""
import base64
import json

import yaml

import o1link as o

GNB_CFG = yaml.safe_dump({"remote_control": {"enabled": True, "bind_addr": "0.0.0.0", "port": 8001}})


def pod(name, *, host=False, phase="Running", ip="10.42.166.50", release="rfsim"):
    return {"metadata": {"name": name, "namespace": "tossi-ran", "labels": {"app.kubernetes.io/instance": release}},
            "spec": {"nodeName": "node1", "hostNetwork": host, "volumes": [{"name": "gnb-config", "configMap": {"name": f"{name}-config"}}]},
            "status": {"phase": phase, "podIP": ip, "hostIP": "192.168.1.111"}}


class Kube:
    """kubectl as these calls see it: pods, ConfigMaps, the onboarding, the kubeconfig view, the nodes."""

    def __init__(self, pods, cfgs=None, server="https://127.0.0.1:6443", token_after=0):
        self.pods, self.cfgs, self.server, self.token_after = pods, cfgs or {}, server, token_after
        self.calls, self.applied = [], ""

    def __call__(self, argv, timeout=60, stdin=None):
        self.calls.append(argv)
        a = " ".join(argv)
        if "get pods -A" in a:
            return 0, json.dumps({"items": self.pods}), ""
        if "get configmap" in a:
            name = argv[argv.index("configmap") + 1]
            return (0, json.dumps({"data": {"gnb-config.yml": self.cfgs[name]}}), "") if name in self.cfgs else (1, "", "NotFound")
        if "create namespace" in a:
            return 1, "", 'namespaces "tossi-o1" AlreadyExists'
        if "apply -f -" in a:
            self.applied = stdin
            return 0, "serviceaccount/o1-agent created", ""
        if "get secret" in a:
            if self.token_after > 0:
                self.token_after -= 1
                return 0, json.dumps({"data": {}}), ""
            return 0, json.dumps({"data": {"token": base64.b64encode(b"tok123").decode(), "ca.crt": "Q0E="}}), ""
        if "config view" in a:
            return 0, json.dumps({"clusters": [{"cluster": {"server": self.server}}]}), ""
        if "get nodes" in a:
            return 0, json.dumps({"items": [{"status": {"addresses": [{"type": "InternalIP", "address": "192.168.1.111"}]}}]}), ""
        return 1, "", f"unexpected: {a}"


def test_a_pod_network_gnb_is_offered_at_its_pod_ip():
    k = Kube([pod("rfsim-gnb-0")], {"rfsim-gnb-0-config": GNB_CFG})
    [g] = o.gnbs(["ctx"], k, {("ctx", "rfsim"): "rfsim-gnb"})
    assert (g["suggested_name"], g["ws_host"], g["ws_port"], g["node_ip"], g["usable"]) == ("rfsim-gnb", "10.42.166.50", 8001, "192.168.1.111", True)


def test_a_host_network_gnb_on_loopback_is_listed_not_offered():
    k = Kube([pod("b210-gnb-0", host=True, ip="192.168.1.111")],
             {"b210-gnb-0-config": yaml.safe_dump({"remote_control": {"enabled": True, "bind_addr": "127.0.0.1", "port": 8001}})})
    [g] = o.gnbs(["ctx"], k)
    assert not g["usable"] and "loopback" in g["why"] and g["ws_host"] == "192.168.1.111"


def test_remote_control_off_and_pods_not_running():
    k = Kube([pod("a"), pod("b", phase="Pending")], {"a-config": yaml.safe_dump({"remote_control": {"enabled": False}})})
    got = o.gnbs(["ctx"], k)
    assert len(got) == 1 and not got[0]["usable"] and "remote control is off" in got[0]["why"]


def test_names_are_what_the_o1_agent_takes():
    assert o.slug("rfsim-gnb") == "rfsim-gnb"
    assert o.slug("5G_Lab.Gnb") == "ran-5g-lab-gnb"
    assert len(o.slug("x" * 80)) == 31


def test_onboarding_makes_a_limited_account_and_a_kubeconfig_another_server_can_use():
    k = Kube([], token_after=2)
    got = o.onboard("ctx", k, sleep=lambda s: None)
    cfg = yaml.safe_load(got["kubeconfig"])
    assert got["server_url"] == "https://192.168.1.111:6443"                # loopback replaced by the node's address
    assert cfg["users"][0]["user"]["token"] == "tok123"
    assert cfg["clusters"][0]["cluster"]["certificate-authority-data"] == "Q0E="
    assert cfg["contexts"][0]["context"]["namespace"] == "tossi-o1"
    assert "kind: Role\n" in k.applied and "ClusterRole" not in k.applied   # one namespace, nothing cluster-wide
    assert "secrets" not in k.applied


def test_a_token_that_never_comes_is_an_error():
    k = Kube([], token_after=99)
    try:
        o.onboard("ctx", k, sleep=lambda s: None)
    except RuntimeError as e:
        assert "token was not made" in str(e)
    else:
        raise AssertionError("no error")


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
    print("ok")
