# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0

"""ChartMuseum for rApp onboarding, the way UNMS expects it (live 12-12: onboarding failed with ENOTFOUND chartmuseum.nonrtric)."""
import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from smo_agent import chartmuseum as cm  # noqa: E402

ALL_OK = """@@NS namespace/nonrtric
@@CM configmap/onap-policy-clamp-ac-k8s-ppnt-configmap
@@WL 1
@@SVC 8080
@@READY 1
@@UNMS deployment.apps/tossi-unms
@@ENV TOSSI_X=1
@@DNS true/ClusterFirstWithHostNet
"""


def st(**kw):
    v = cm.parse(ALL_OK)
    v.update(kw)
    return v


class Status(unittest.TestCase):
    def test_all_in_place_is_ready(self):
        s = cm.status(st())
        self.assertEqual((s["state"], s["can_install"], s["can_verify"]), ("ready", True, True))

    def test_missing_chartmuseum_is_incomplete_and_installable(self):
        s = cm.status(st(svc_port="", ready=False, whitelisted=False))
        self.assertEqual((s["state"], s["can_install"], s["can_verify"]), ("incomplete", True, False))
        self.assertIn("not installed", s["missing"][0])
        self.assertIn("does not allow", s["missing"][1])

    def test_stop_and_report_cases_block_the_install(self):
        for kw in ({"ns": False}, {"cm": False}, {"env": {"CHART_REPO_ADDRESS": "http://other:8080"}}):
            s = cm.status(st(**kw))
            self.assertEqual((s["state"], s["can_install"]), ("blocked", False), kw)
            self.assertTrue(s["blocked"])

    def test_host_network_without_cluster_dns_needs_the_cluster_ip(self):
        self.assertIn("ClusterIP", " ".join(cm.status(st(dns="true/ClusterFirst"))["missing"]))

    def test_verify_runs_the_four_checks_only(self):
        titles = [t for t, _ in cm.verify_steps(st(unms=True))]
        self.assertEqual([t.split(",")[0] for t in titles], ["UNMS: check 1", "UNMS: check 2", "UNMS: check 3", "UNMS: check 4"])


class Steps(unittest.TestCase):
    def test_the_manifest_is_the_one_unms_expects(self):
        m = cm.MANIFEST
        for need in ("name: chartmuseum", "namespace: nonrtric", "port: 8080", "ghcr.io/helm/chartmuseum:v0.16.2",
                     "DISABLE_API, value: \"false\"", "ALLOW_OVERWRITE, value: \"true\"", "path: /health",
                     "claimName: chartmuseum-charts", "storage: 2Gi", "type: Recreate"):
            self.assertIn(need, m)

    def test_the_test_chart_comes_out_of_the_csar(self):
        self.assertEqual(cm.test_chart()[:2], b"\x1f\x8b")         # a gzip (the chart .tgz)

    def test_the_fix_runs_the_spec_in_order_and_reports_each_check(self):
        titles = [t for t, _ in cm.fix_steps(st(unms=True))]
        self.assertEqual(titles[0], "UNMS: ChartMuseum storage class, volume, Deployment and Service")
        self.assertTrue(any("ACM Kubernetes participant" in t for t in titles))
        self.assertEqual([t.split(",")[0] for t in titles[-4:]],
                         ["UNMS: check 1", "UNMS: check 2", "UNMS: check 3", "UNMS: check 4"])

    def test_never_install_base_or_helm_upgrade(self):
        import shlex
        every = " ".join(c for _, c in cm.fix_steps(st(unms=True))).replace(shlex.quote(cm.HELM_NOTE), "")
        self.assertNotIn("install-base", every)
        self.assertNotIn("helm upgrade", every)
        self.assertNotIn("8879", every)


class AllowList(unittest.TestCase):
    TEXT = """participant:
  intermediaryParameters:
    x: 1
  localChartDirectory: /home/policy/local-charts
helm:
  repos:
    - repoName: kong
      address: https://charts.konghq.com
    - repoName: bitnami
      address: https://charts.bitnami.com/bitnami
  protocols: [http, https]
"""

    def _run(self, text):
        import json
        import subprocess
        import tempfile
        cmj = {"kind": "ConfigMap", "data": {cm.PPNT_KEY: text}}
        with tempfile.TemporaryDirectory() as d:
            kc = os.path.join(d, "kubectl")
            with open(kc, "w") as fh:
                fh.write("#!/bin/sh\ncat <<'EOF'\n" + json.dumps(cmj) + "\nEOF\n")
            os.chmod(kc, 0o755)
            env = {**os.environ, "PATH": d + os.pathsep + os.environ["PATH"]}
            r = subprocess.run([sys.executable, "-c", cm.EDIT_PY, cm.URL, cm.PPNT_KEY, "onap", cm.PPNT_CM],
                               capture_output=True, text=True, env=env)
            out = None
            if os.path.exists("/tmp/tossi-ppnt-cm.json"):
                out = json.load(open("/tmp/tossi-ppnt-cm.json"))["data"][cm.PPNT_KEY]
                os.remove("/tmp/tossi-ppnt-cm.json")
            return r.returncode, out

    def test_appended_with_the_same_indentation_keeping_kong_and_bitnami(self):
        rc, out = self._run(self.TEXT)
        self.assertEqual(rc, 0)
        self.assertIn("    - repoName: bitnami\n      address: https://charts.bitnami.com/bitnami\n"
                      "    - address: http://chartmuseum.nonrtric:8080\n      repoName: chartmuseum\n  protocols", out)
        self.assertIn("repoName: kong", out)

    def test_already_allowed_changes_nothing(self):
        rc, out = self._run(self.TEXT.replace("bitnami.com/bitnami", "bitnami.com/bitnami\n    - repoName: chartmuseum\n"
                                              "      address: http://chartmuseum.nonrtric:8080"))
        self.assertEqual((rc, out), (10, None))


class Prereq(unittest.TestCase):
    def test_ready_needs_no_steps(self):
        self.assertEqual(cm.prereq_steps(st())[1], [])

    def test_no_smo_yet_is_noted_not_installed(self):
        note, steps = cm.prereq_steps(st(ns=False))
        self.assertEqual(steps, [])
        self.assertIn("cannot be installed yet", note)

    def test_missing_runs_the_install_steps(self):
        note, steps = cm.prereq_steps(st(svc_port="", ready=False))
        self.assertTrue(steps and steps[0][0].startswith("UNMS: ChartMuseum storage class"))

    def test_no_default_class_makes_the_smo_class_default(self):
        c = cm.apply_cmd()
        self.assertIn("for c in smo-storage microk8s-hostpath openebs-hostpath", c)
        self.assertIn("kubectl patch storageclass \"$SC\"", c)
        self.assertIn("grep -vx __SC__", c)


if __name__ == "__main__":
    unittest.main()
