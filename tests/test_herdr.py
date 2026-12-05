import subprocess
import unittest

from herdr_live.herdr import HerdrClient, HerdrError, filter_agent_panes


class FakeRunner:
    def __init__(self, stdout="", returncode=0, stderr="", exc=None):
        self.calls = []
        self.kwargs = []
        self._result = subprocess.CompletedProcess([], returncode, stdout, stderr)
        self._exc = exc

    def __call__(self, argv, **kwargs):
        self.calls.append(argv)
        self.kwargs.append(kwargs)
        if self._exc:
            raise self._exc
        return self._result


class HerdrClientTests(unittest.TestCase):
    def test_list_panes_parses_result(self):
        r = FakeRunner('{"result":{"panes":[{"pane_id":"w1:p1"}]}}')
        panes = HerdrClient("herdr", r).list_panes()
        self.assertEqual(panes, [{"pane_id": "w1:p1"}])
        self.assertEqual(r.calls[0], ["herdr", "pane", "list"])
        self.assertEqual(r.kwargs[0]["timeout"], 5)

    def test_list_workspaces(self):
        r = FakeRunner('{"result":{"workspaces":[{"workspace_id":"wW"}]}}')
        self.assertEqual(HerdrClient("herdr", r).list_workspaces(), [{"workspace_id": "wW"}])
        self.assertEqual(r.calls[0], ["herdr", "workspace", "list"])

    def test_list_tabs(self):
        r = FakeRunner('{"result":{"tabs":[{"tab_id":"wW:t1","label":"api"}]}}')
        self.assertEqual(HerdrClient("herdr", r).list_tabs(), [{"tab_id": "wW:t1", "label": "api"}])
        self.assertEqual(r.calls[0], ["herdr", "tab", "list"])

    def test_shell_pid(self):
        r = FakeRunner('{"result":{"process_info":{"shell_pid":80905}}}')
        self.assertEqual(HerdrClient("herdr", r).shell_pid("w1:p1"), 80905)
        self.assertEqual(r.calls[0], ["herdr", "pane", "process-info", "--pane", "w1:p1"])

    def test_read_pane_args_and_raw_stdout(self):
        r = FakeRunner("not json \x1b[0m")
        out = HerdrClient("herdr", r).read_pane("w1:p1", "ansi")
        self.assertEqual(out, "not json \x1b[0m")
        self.assertEqual(
            r.calls[0],
            ["herdr", "pane", "read", "w1:p1", "--source", "visible", "--format", "ansi"],
        )

    def test_process_cmdlines(self):
        r = FakeRunner(
            '{"result":{"process_info":{"foreground_processes":'
            '[{"cmdline":"python3 /x/run.py list"},{"argv":["zsh"]}]}}}'
        )
        cmdlines = HerdrClient("herdr", r).process_cmdlines("w1:p1")
        self.assertEqual(cmdlines, ["python3 /x/run.py list", ""])
        self.assertEqual(r.calls[0], ["herdr", "pane", "process-info", "--pane", "w1:p1"])

    def test_run_empty_stdout(self):
        self.assertEqual(HerdrClient("herdr", FakeRunner("")).run("x"), {})

    def test_run_nonzero_raises_herdr_error(self):
        r = FakeRunner(returncode=1, stderr="boom\nmore")
        with self.assertRaises(HerdrError) as cm:
            HerdrClient("herdr", r).run("pane", "list")
        self.assertIn("boom", str(cm.exception))
        self.assertNotIn("more", str(cm.exception))

    def test_read_pane_missing_raises(self):
        with self.assertRaises(HerdrError):
            HerdrClient("herdr", FakeRunner(returncode=1, stderr="no pane")).read_pane("x", "text")

    def test_invalid_json_raises(self):
        with self.assertRaises(HerdrError):
            HerdrClient("herdr", FakeRunner("{oops")).run("pane", "list")

    def test_timeout_and_missing_binary_raise(self):
        for exc in (subprocess.TimeoutExpired("herdr", 5), FileNotFoundError("herdr")):
            with self.assertRaises(HerdrError):
                HerdrClient("herdr", FakeRunner(exc=exc)).list_panes()


class FilterTests(unittest.TestCase):
    def test_filter_agent_panes(self):
        panes = [
            {"pane_id": "a", "workspace_id": "w1", "agent_session": {"agent": "claude"}},
            {"pane_id": "b", "workspace_id": "w2", "agent_session": {"agent": "codex"}},
            {"pane_id": "c", "workspace_id": "w1"},
            {"pane_id": "d", "workspace_id": "wL", "agent_session": {"agent": "claude"}},
        ]
        out = filter_agent_panes(panes, ("claude", "codex"), "wL")
        self.assertEqual([p["pane_id"] for p in out], ["a", "b"])

    def test_empty_agent_list_means_every_agent(self):
        panes = [
            {"pane_id": "a", "workspace_id": "w1", "agent_session": {"agent": "muse"}},
            {"pane_id": "b", "workspace_id": "w1", "agent_session": {"agent": "claude"}},
            {"pane_id": "c", "workspace_id": "w1", "agent_session": {}},
            {"pane_id": "d", "workspace_id": "w1"},
        ]
        out = filter_agent_panes(panes, (), None)
        self.assertEqual([p["pane_id"] for p in out], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
