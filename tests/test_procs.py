import unittest

from herdr_live.herdr import HerdrError
from herdr_live.procs import (
    AgentDetector, agent_in_tree, kind_of, parse_ps, with_detected_agents,
)

# shell 100 (atuin pty-proxy) -> zsh 101 -> claude 102 -> MCP helpers
# shell 200 -> zsh 201 -> node .../bin/codex
# shell 300 -> zsh 301 (no agent)
PS = """
  100     1 atuin pty-proxy --shell /bin/zsh
  101   100 /bin/zsh -l
  102   101 /Users/me/.local/bin/claude --resume abc
  103   102 codex mcp-server
  104   102 node /Users/me/mcp-server.js
  200     1 /bin/zsh -l
  201   200 /bin/zsh
  202   201 node /opt/homebrew/lib/node_modules/@openai/codex/bin/codex.js
  300     1 /bin/zsh -l
  301   300 vim notes.md
"""


class KindOfTest(unittest.TestCase):
    def test_executable_name(self):
        self.assertEqual(kind_of(["/Users/me/.local/bin/claude", "--resume"]), "claude")
        self.assertEqual(kind_of(["muse"]), "muse")

    def test_versioned_binary(self):
        self.assertEqual(kind_of(["/Users/me/.local/bin/muse-bin-1.4.25-R9361.1"]), "muse")
        self.assertEqual(kind_of(["claude-2.1.3"]), "claude")
        self.assertIsNone(kind_of(["codex-helper"]))
        self.assertIsNone(kind_of(["pip"]))

    def test_interpreter_wrapper(self):
        self.assertEqual(kind_of(["node", "/x/bin/codex.js"]), "codex")
        self.assertEqual(kind_of(["node", "/x/mcp-server.js"]), None)

    def test_other_programs(self):
        self.assertIsNone(kind_of(["vim", "claude"]))
        self.assertIsNone(kind_of([]))


class TreeTest(unittest.TestCase):
    def setUp(self):
        self.children = parse_ps(PS)

    def test_shallowest_agent_wins_over_its_helpers(self):
        self.assertEqual(agent_in_tree(100, self.children), "claude")

    def test_wrapped_agent(self):
        self.assertEqual(agent_in_tree(200, self.children), "codex")

    def test_no_agent(self):
        self.assertIsNone(agent_in_tree(300, self.children))
        self.assertIsNone(agent_in_tree(999, self.children))


class FakeClient:
    def __init__(self, shells):
        self.shells = shells
        self.calls = 0

    def shell_pid(self, pane_id):
        self.calls += 1
        if pane_id not in self.shells:
            raise HerdrError("no such pane")
        return self.shells[pane_id]


class DetectorTest(unittest.TestCase):
    def test_kinds_per_pane_and_shell_pid_cached(self):
        client = FakeClient({"a": 100, "b": 200, "c": 300})
        detector = AgentDetector(client, run_ps=lambda: PS)
        self.assertEqual(detector.kinds(["a", "b", "c", "gone"]), {"a": "claude", "b": "codex"})
        calls = client.calls
        detector.kinds(["a", "b", "c"])
        self.assertEqual(client.calls, calls)

    def test_ps_failure_detects_nothing(self):
        def broken():
            raise OSError("ps failed")
        detector = AgentDetector(FakeClient({"a": 100}), run_ps=broken)
        self.assertEqual(detector.kinds(["a"]), {})


class WithDetectedAgentsTest(unittest.TestCase):
    def test_detected_kind_replaces_stale_label(self):
        panes = [
            {"pane_id": "a", "agent_session": {"agent": "codex", "value": "id"}},
            {"pane_id": "b"},
            {"pane_id": "c", "agent_session": {"agent": "codex"}},
        ]
        out = with_detected_agents(panes, {"a": "claude", "b": "claude"})
        self.assertEqual(out[0]["agent_session"], {"agent": "claude", "value": "id"})
        self.assertEqual(out[1]["agent_session"], {"agent": "claude"})
        self.assertIs(out[2], panes[2])
        self.assertEqual(panes[0]["agent_session"]["agent"], "codex")
