import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from herdr_live.bootstrap import ensure_live_workspace, pid_runs_role, runs_role
from herdr_live.herdr import HerdrError
from herdr_live.state import write_pidfile

RUN_PY = Path("/opt/herdr-live/run.py")


class FakeClient:
    """Records herdr calls and answers from an in-memory layout."""

    def __init__(self, workspaces, panes, cmdlines=None):
        self.workspaces = list(workspaces)
        self.panes = list(panes)
        self.cmdlines = dict(cmdlines or {})
        self.calls = []

    def list_workspaces(self):
        return list(self.workspaces)

    def list_panes(self):
        return list(self.panes)

    def process_cmdlines(self, pane_id):
        value = self.cmdlines.get(pane_id, [])
        if isinstance(value, Exception):
            raise value
        return list(value)

    def run(self, *args):
        self.calls.append(args)
        if args[:2] == ("workspace", "create"):
            self.workspaces.append({"workspace_id": "wN", "label": "LIVE"})
            self.panes.append({"pane_id": "wN:p1", "workspace_id": "wN"})
        elif args[:2] == ("pane", "split"):
            self.panes.append({"pane_id": "wN:p2", "workspace_id": "wN"})
        return {}

    def commands(self, *prefix):
        return [c for c in self.calls if c[: len(prefix)] == prefix]


def _live_client(cmdlines=None):
    return FakeClient(
        [{"workspace_id": "w1", "label": "ORKONO"}, {"workspace_id": "wL", "label": "LIVE"}],
        [
            {"pane_id": "w1:p1", "workspace_id": "w1"},
            {"pane_id": "wL:p1", "workspace_id": "wL"},
            {"pane_id": "wL:p2", "workspace_id": "wL"},
        ],
        cmdlines,
    )


def _splitting_run(client, new_pane):
    original = client.run

    def run(*args):
        if args[:2] == ("pane", "split"):
            client.calls.append(args)
            client.panes.append({"pane_id": new_pane, "workspace_id": "wL"})
            return {}
        return original(*args)

    return run


def _ours(role):
    return [f"/usr/bin/python3 {RUN_PY} {role}"]


class EnsureLiveWorkspaceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_ensure_creates_workspace_and_split(self):
        client = FakeClient([{"workspace_id": "w1", "label": "ORKONO"}], [])
        ws_id = ensure_live_workspace(client, self.dir, RUN_PY)
        self.assertEqual(ws_id, "wN")
        create = client.commands("workspace", "create")
        self.assertEqual(len(create), 1)
        self.assertIn("--label", create[0])
        self.assertEqual(create[0][create[0].index("--label") + 1], "LIVE")
        self.assertIn("--no-focus", create[0])
        split = client.commands("pane", "split")
        self.assertEqual(len(split), 1)
        self.assertEqual(split[0][2], "wN:p1")
        runs = client.commands("pane", "run")
        self.assertEqual([r[2] for r in runs], ["wN:p1", "wN:p2"])
        self.assertTrue(runs[0][3].endswith(f"{RUN_PY} list"))
        self.assertTrue(runs[1][3].endswith(f"{RUN_PY} viewer"))
        clears = client.commands("pane", "send-keys")
        self.assertEqual(clears, [("pane", "send-keys", "wN:p1", "ctrl+u"),
                                  ("pane", "send-keys", "wN:p2", "ctrl+u")])
        self.assertLess(client.calls.index(clears[1]), client.calls.index(runs[1]))
        self.assertEqual((self.dir / "live_workspace").read_text(), "wN")
        stored = json.loads((self.dir / "live_panes.json").read_text())
        self.assertEqual(stored, {"list": "wN:p1", "viewer": "wN:p2"})

    def test_ensure_takes_startup_lock(self):
        client = FakeClient([{"workspace_id": "w1", "label": "ORKONO"}], [])
        self.assertEqual(ensure_live_workspace(client, self.dir, RUN_PY), "wN")
        self.assertTrue((self.dir / "startup.lock").exists())

    def test_ensure_reuses_existing_workspace(self):
        (self.dir / "live_panes.json").write_text(
            json.dumps({"list": "wL:p1", "viewer": "wL:p2"})
        )
        client = _live_client({"wL:p1": _ours("list"), "wL:p2": _ours("viewer")})
        self.assertEqual(ensure_live_workspace(client, self.dir, RUN_PY), "wL")
        self.assertEqual(client.commands("workspace", "create"), [])
        self.assertEqual(client.commands("pane", "split"), [])
        self.assertEqual(client.commands("pane", "run"), [])
        self.assertEqual((self.dir / "live_workspace").read_text(), "wL")

    def test_ensure_restarts_missing_processes(self):
        client = _live_client({"wL:p1": ["-zsh"], "wL:p2": ["vim notes"]})
        self.assertEqual(ensure_live_workspace(client, self.dir, RUN_PY), "wL")
        self.assertEqual(client.commands("workspace", "create"), [])
        self.assertEqual(client.commands("pane", "split"), [])
        runs = client.commands("pane", "run")
        self.assertEqual([r[2] for r in runs], ["wL:p1", "wL:p2"])
        self.assertTrue(runs[0][3].endswith("list"))
        self.assertTrue(runs[1][3].endswith("viewer"))

    def test_pidfile_counts_as_running_when_pid_runs_role(self):
        write_pidfile(self.dir, "list", 101, "wL:p1")
        write_pidfile(self.dir, "viewer", 102, "wX:p9")
        client = _live_client({"wL:p1": ["atuin pty-proxy"], "wL:p2": ["atuin pty-proxy"]})
        with mock.patch("herdr_live.bootstrap.pid_runs_role", return_value=True) as check:
            ensure_live_workspace(client, self.dir, RUN_PY)
        check.assert_called_once_with(101, "list")
        runs = client.commands("pane", "run")
        self.assertEqual([r[2] for r in runs], ["wL:p2"])

    def test_pidfile_ignored_when_pid_is_gone(self):
        write_pidfile(self.dir, "list", 101, "wL:p1")
        client = _live_client({"wL:p1": ["atuin pty-proxy"]})
        with mock.patch("herdr_live.bootstrap.pid_runs_role", return_value=False):
            ensure_live_workspace(client, self.dir, RUN_PY)
        self.assertEqual(len(client.commands("pane", "run")), 2)

    def test_ensure_keeps_running_viewer_when_list_pane_closed(self):
        (self.dir / "live_panes.json").write_text(
            json.dumps({"list": "wL:p1", "viewer": "wL:p2"})
        )
        client = FakeClient(
            [{"workspace_id": "wL", "label": "LIVE"}],
            [{"pane_id": "wL:p2", "workspace_id": "wL"}],
            {"wL:p2": _ours("viewer")},
        )
        client.run = _splitting_run(client, "wL:p3")
        ensure_live_workspace(client, self.dir, RUN_PY)
        self.assertEqual(len(client.commands("pane", "split")), 1)
        runs = client.commands("pane", "run")
        self.assertEqual([r[2] for r in runs], ["wL:p3"])
        self.assertTrue(runs[0][3].endswith(f"{RUN_PY} list"))
        stored = json.loads((self.dir / "live_panes.json").read_text())
        self.assertEqual(stored, {"list": "wL:p3", "viewer": "wL:p2"})

    def test_ensure_detects_swapped_roles(self):
        client = _live_client({"wL:p1": _ours("viewer"), "wL:p2": _ours("list")})
        ensure_live_workspace(client, self.dir, RUN_PY)
        self.assertEqual(client.commands("pane", "run"), [])

    def test_process_info_error_falls_back_to_pidfile(self):
        write_pidfile(self.dir, "list", 101, "wL:p1")
        write_pidfile(self.dir, "viewer", 102, "wL:p2")
        error = HerdrError("process-info failed")
        client = _live_client({"wL:p1": error, "wL:p2": error})
        with mock.patch("herdr_live.bootstrap.pid_runs_role", return_value=True):
            self.assertEqual(ensure_live_workspace(client, self.dir, RUN_PY), "wL")
        self.assertEqual(client.commands("pane", "run"), [])

    def test_pane_command_forwards_state_dir(self):
        client = _live_client()
        ensure_live_workspace(client, self.dir, RUN_PY)
        command = client.commands("pane", "run")[0][3]
        self.assertIn(f"HERDR_PLUGIN_STATE_DIR={self.dir}", command)


class RunsRoleTest(unittest.TestCase):
    def test_matches_run_py_and_role(self):
        self.assertTrue(runs_role(_ours("list"), "list"))

    def test_rejects_other_role_or_script(self):
        self.assertFalse(runs_role(_ours("viewer"), "list"))
        self.assertFalse(runs_role(["python3 other.py list"], "list"))
        self.assertFalse(runs_role([], "list"))


    def test_pid_runs_role_checks_real_process(self):
        self.assertFalse(pid_runs_role(os.getpid(), "list"))
        self.assertFalse(pid_runs_role(2**22 + 12345, "list"))


if __name__ == "__main__":
    unittest.main()
