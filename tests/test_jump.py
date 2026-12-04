import unittest

from herdr_live.herdr import HerdrError
from herdr_live.jump import go_to_pane

PANES = [{"pane_id": "w2:p3", "workspace_id": "w2", "tab_id": "w2:t5"}]


class FakeClient:
    def __init__(self, panes=PANES, fail_on=None):
        self.panes = panes
        self.calls = []
        self.fail_on = fail_on

    def list_panes(self):
        return self.panes

    def run(self, *args):
        self.calls.append(args)
        if self.fail_on and args[0] == self.fail_on:
            raise HerdrError(f"herdr {' '.join(args)} failed: boom")
        return {}


class GoToPaneTest(unittest.TestCase):
    def test_focuses_workspace_then_tab(self):
        client = FakeClient()
        self.assertIsNone(go_to_pane(client, "w2:p3"))
        self.assertEqual(client.calls, [("workspace", "focus", "w2"), ("tab", "focus", "w2:t5")])

    def test_closed_pane_reports_and_does_nothing(self):
        client = FakeClient()
        self.assertEqual(go_to_pane(client, "w9:p1"), "Pane closed: w9:p1")
        self.assertEqual(client.calls, [])

    def test_missing_tab_id(self):
        client = FakeClient(panes=[{"pane_id": "w2:p3", "workspace_id": "w2"}])
        self.assertIn("No workspace/tab", go_to_pane(client, "w2:p3"))
        self.assertEqual(client.calls, [])

    def test_herdr_error_becomes_message(self):
        client = FakeClient(fail_on="tab")
        self.assertIn("boom", go_to_pane(client, "w2:p3"))
