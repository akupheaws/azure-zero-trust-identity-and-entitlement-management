import json
import unittest
from pathlib import Path
from unittest.mock import Mock

from ciem.collect import Azure, collect
from ciem.review import dashboard, instant, review


class Review(unittest.TestCase):
    def setUp(self):
        self.s = json.loads(Path("demo/snapshot.json").read_text())

    def rows(self):
        return review(self.s)["rows"]

    def test_nested(self):
        alex = [r for r in self.rows() if r["subject"] == "alex"]
        self.assertEqual([r["role"] for r in alex], ["Owner", "Reader"])
        self.assertEqual(alex[0]["path"], ["ops", "oncall", "alex"])

    def test_priorities(self):
        self.assertEqual([r["priority"] for r in self.rows()].count("P1"), 2)

    def test_disabled(self):
        self.assertIn("Disabled identity", next(r for r in self.rows() if r["subject"] == "sam")["reasons"])

    def test_time_boundary(self):
        self.s["as_of"] = "2026-04-01T11:59:59Z"
        self.assertEqual([r["state"] for r in self.rows() if r["subject"] == "jo"], ["eligible"])

    def test_future(self):
        self.s["grants"][1]["start"] = "2027-01-01T12:00:00Z"
        self.assertNotIn("A2", [r["id"] for r in self.rows()])

    def test_cycle(self):
        self.s["principals"]["oncall"]["members"].append("ops")
        self.assertIn("Group cycle at ops", review(self.s)["gaps"])
        self.assertEqual(len(self.rows()), 5)

    def test_credential_window(self):
        password = self.s["principals"]["app"]["passwords"][0]
        for when, count in [("2026-05-01T12:00:00Z", 1), ("2026-05-01T12:00:01Z", 0)]:
            password["expires"] = when
            self.assertEqual(len(review(self.s)["credentials"]), count)

    def test_unknown(self):
        del self.s["principals"]["alex"]
        self.assertIn("Unresolved principal alex", review(self.s)["gaps"])

    def test_escape(self):
        self.s["principals"]["alex"]["name"] = "<script>alert(1)</script>"
        self.assertNotIn("<script>", dashboard(review(self.s)))

    def test_naive(self):
        with self.assertRaises(ValueError):
            instant("2026-04-01")

    def test_report_only(self):
        p = json.loads(Path("policies/report-only.json").read_text())
        self.assertEqual(p["state"], "enabledForReportingButNotEnforced")
        self.assertTrue(p["conditions"]["users"]["excludeUsers"])


class Api(unittest.TestCase):
    def setUp(self):
        self.api = Azure("11111111-1111-4111-8111-111111111111")

    def test_host_allowlist(self):
        with self.assertRaises(ValueError):
            self.api.request("https://graph.microsoft.com.example.org/v1.0")

    def test_repeated_page(self):
        self.api.request = Mock(return_value={"value": [], "nextLink": "same"})
        with self.assertRaises(ValueError):
            list(self.api.pages("same"))

    def test_truncated(self):
        self.api.request = Mock(return_value={"data": [], "resultTruncated": "true"})
        with self.assertRaises(ValueError):
            list(self.api.resources())

    def test_arg_paging(self):
        self.api.request = Mock(side_effect=[{"data": [1], "$skipToken": "more"}, {"data": [2]}])
        self.assertEqual(list(self.api.resources()), [1, 2])

    def test_collection(self):
        uid = "22222222-2222-4222-8222-222222222222"
        props = dict(principalId=uid, principalType="User", roleDefinitionId="roles/r",
                     scope="/subscriptions/"+self.api.subscription)
        self.api.resources = Mock(return_value=[
            dict(name="r", type="a/roleDefinitions", properties=dict(roleName="Owner", type="BuiltInRole")),
            dict(id="a", type="a/roleAssignments", properties=props)])
        self.api.pages = Mock(return_value=[dict(id="b", properties=props)])
        self.api.request = Mock(return_value={"displayName": "Alex", "accountEnabled": True})
        rows = review(collect(self.api))["rows"]
        self.assertEqual([r["priority"] for r in rows], ["P1", "P2"])
