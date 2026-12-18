import json
import unittest
from pathlib import Path
from unittest.mock import Mock

from ciem.collect import assignment_windows, attach_window, collect
from ciem.review import dashboard, instant, review


class Evidence(unittest.TestCase):
    def setUp(self):
        self.snapshot = json.loads(Path("demo/snapshot.json").read_text())
        self.now = instant(self.snapshot["as_of"])
        self.grant = dict(id="a", scope="/subscriptions/demo", role_id="contributor", principal="alex")
        self.schedule = dict(id="S1", properties=dict(
            originRoleAssignmentId="A", principalId="Alex", scope="/SUBSCRIPTIONS/demo",
            roleDefinitionId="roles/Contributor", startDateTime="2026-04-01T11:30:00Z",
            endDateTime="2026-04-01T12:30:00Z"))
        self.gaps = []

    def match(self, *records):
        windows = assignment_windows(records, self.now, self.gaps)
        attach_window(self.grant, windows.get("a"), self.gaps)

    def test_current_schedule(self):
        self.match(self.schedule)
        self.assertEqual(self.grant["schedule_id"], "S1")
        self.assertEqual(self.grant["end"], "2026-04-01T12:30:00Z")

    def test_conflicting_windows(self):
        self.match(self.schedule, self.schedule)
        self.assertNotIn("end", self.grant)
        self.assertTrue(self.gaps)

    def test_mismatched_principal(self):
        self.schedule["properties"]["principalId"] = "sam"
        self.match(self.schedule)
        self.assertNotIn("end", self.grant)
        self.assertTrue(self.gaps)

    def test_expired_schedule_does_not_hide_active_record(self):
        self.schedule["properties"]["endDateTime"] = self.snapshot["as_of"]
        self.match(self.schedule)
        self.assertNotIn("end", self.grant)

    def test_multiple_routes_one_subject(self):
        self.snapshot["principals"]["ops"]["members"].append("alex")
        self.assertEqual(review(self.snapshot)["assignments"]["A1"],
                         dict(paths=3, subjects=["alex", "sam"]))

    def test_ambiguous_id_rejected(self):
        self.snapshot["grants"][1]["id"] = "a1"
        with self.assertRaisesRegex(ValueError, "duplicate"):
            review(self.snapshot)

    def test_invalid_time_range(self):
        self.snapshot["grants"][2]["start"] = "2027-01-01T12:00:00Z"
        with self.assertRaisesRegex(ValueError, "precede"):
            review(self.snapshot)

    def test_untrusted_assignment_id(self):
        self.snapshot["grants"][0]["id"] = '"><script>alert(1)</script>'
        page = dashboard(review(self.snapshot))
        self.assertNotIn("<script>alert", page)
        self.assertIn("&lt;script&gt;", page)

    def test_access_denied_stops_collection(self):
        api = Mock(subscription="demo")
        api.resources.return_value = []
        api.pages.side_effect = PermissionError()
        with self.assertRaises(PermissionError):
            collect(api)
