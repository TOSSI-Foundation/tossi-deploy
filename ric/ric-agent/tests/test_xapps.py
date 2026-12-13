# SPDX-FileCopyrightText: 2026 TOSSI Foundation
# SPDX-License-Identifier: Apache-2.0
import unittest

from ric_agent import xapps


class Xapps(unittest.TestCase):
    def test_the_handover_chart_is_complete_and_pulls_from_docker_hub_only(self):
        files = dict(xapps.chart_files("handover-xapp"))
        self.assertTrue({"Chart.yaml", "values.yaml", "templates/deployment.yaml", "config/config-file.json"} <= set(files))
        self.assertNotIn("127.0.0.1:5000", "".join(files.values()))
        self.assertIn("registry: docker.io/tossifoundation", files["values.yaml"])

    def test_the_image_goes_into_the_first_container_which_keeps_its_name_and_command(self):
        import yaml
        got = yaml.safe_load(xapps.image_values("handover-xapp", "docker.io/someone/ho:2.0"))["containers"]
        self.assertEqual(got[0]["image"], {"name": "ho", "registry": "docker.io/someone", "tag": "2.0"})
        self.assertEqual(got[0]["name"], "handover-xapp")             # Helm replaces the list: a container without its name is refused
        self.assertIn("ho_xapp.py", got[0]["command"])

    def test_only_a_policy_type_the_ric_lacks_is_created(self):
        x = xapps.BY_NAME["handover-xapp"]
        self.assertEqual([t["policy_type_id"] for t in xapps.missing_types("[]", x)], [20100])
        self.assertEqual(xapps.missing_types("[20000, 20100]", x), [])
        self.assertEqual(len(xapps.missing_types("not json", x)), 1)

    def test_an_installed_xapp_shows_its_release_and_ready_pods(self):
        x = xapps.BY_NAME["handover-xapp"]
        pods = [{"metadata": {"labels": {"release": "handover-xapp"}}, "status": {"containerStatuses": [{"ready": True}]}},
                {"metadata": {"labels": {"release": "other"}}, "status": {"containerStatuses": [{"ready": False}]}}]
        v = xapps.view(x, [{"name": "handover-xapp", "status": "deployed", "chart": "handover-xapp-1.0.0"}], pods)
        self.assertEqual((v["installed"], v["release_status"], v["pods"], v["ready"], v["a1_types"]), (True, "deployed", 1, 1, [20100]))
        self.assertFalse(xapps.view(x, [], [])["installed"])

    PODS = [
        {"metadata": {"name": "ho-b", "labels": {"release": "ho"}}, "spec": {"containers": [{"name": "ho"}, {"name": "side"}]},
         "status": {"phase": "Running", "containerStatuses": [
             {"ready": False, "restartCount": 4, "state": {"waiting": {"reason": "CrashLoopBackOff"}}}, {"ready": True, "restartCount": 0, "state": {"running": {}}}]}},
        {"metadata": {"name": "ho-a", "labels": {"release": "ho"}}, "spec": {"containers": [{"name": "ho"}]},
         "status": {"phase": "Running", "containerStatuses": [{"ready": True, "restartCount": 0, "state": {"running": {}}}]}},
        {"metadata": {"name": "other", "labels": {"release": "x"}}, "spec": {"containers": [{"name": "o"}]}, "status": {}},
    ]

    def test_the_log_reader_lists_only_the_pods_of_that_xapp_with_why_one_is_not_ready(self):
        got = xapps.pods_of("ho", self.PODS)
        self.assertEqual([(p["name"], p["state"], p["ready"], p["restarts"]) for p in got],
                         [("ho-a", "Running", True, 0), ("ho-b", "CrashLoopBackOff", False, 4)])
        self.assertEqual(got[1]["containers"], ["ho", "side"])
        self.assertEqual(xapps.pods_of("none", self.PODS), [])

    def test_the_log_comes_from_the_pod_that_is_not_ready_unless_one_is_asked_and_a_name_is_only_matched_never_used(self):
        pods = xapps.pods_of("ho", self.PODS)
        self.assertEqual(xapps.choose(pods)[0]["name"], "ho-b")                      # a crash loop first
        self.assertEqual(xapps.choose(pods, "ho-a")[0]["name"], "ho-a")
        self.assertEqual(xapps.choose(pods, "ho-b", "side")[1], "side")
        p, c = xapps.choose(pods, "x; rm -rf /", "$(id)")                           # not in the list: ignored
        self.assertEqual((p["name"], c), ("ho-b", "ho"))


if __name__ == "__main__":
    unittest.main()
