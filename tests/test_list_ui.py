import tempfile
import unittest
from pathlib import Path

from herdr_live.activity import PaneActivity
from herdr_live.ansi import display_width
from herdr_live.list_ui import (
    Row, UiState, build_rows, draw_text, handle_input, parse_click, render, scan,
)
from herdr_live.activity import ActivityTracker
from herdr_live.config import Config
from herdr_live.herdr import HerdrError
from herdr_live.state import read_selected

PANES = {
    "a": {"pane_id": "a", "workspace_id": "w1", "tab_id": "w1:t1", "terminal_title_stripped": "one",
          "agent_session": {"agent": "claude"}},
    "b": {"pane_id": "b", "workspace_id": "w1", "terminal_title_stripped": "two",
          "agent_session": {"agent": "codex"}},
    "c": {"pane_id": "c", "workspace_id": "w2", "terminal_title_stripped": "three",
          "agent_session": {"agent": "claude"}},
}
LABELS = {"w1": "ORKONO"}


def _rows(selected=None):
    active = [PaneActivity("b", 95.0), PaneActivity("a", 50.0)]
    return build_rows(active, PANES, LABELS, selected, 100.0)


def _row(pane_id="a", active=True):
    return Row(pane_id, "WS", "title", "claude", "5s", active)


class BuildRowsTest(unittest.TestCase):
    def test_build_rows_order_and_labels(self):
        rows = _rows()
        self.assertEqual([r.pane_id for r in rows], ["b", "a"])
        self.assertEqual(rows[0].workspace, "ORKONO")
        self.assertEqual(rows[0].age, "5s")
        self.assertEqual(rows[0].title, "two")
        self.assertEqual(rows[0].agent, "codex")

    def test_tab_label_from_tab_list(self):
        rows = build_rows([PaneActivity("a", 99.0), PaneActivity("b", 98.0)], PANES, LABELS,
                          None, 100.0, tab_labels={"w1:t1": "backend"})
        self.assertEqual([r.tab for r in rows], ["backend", ""])

    def test_workspace_falls_back_to_id(self):
        rows = build_rows([PaneActivity("c", 99.0)], PANES, LABELS, None, 100.0)
        self.assertEqual(rows[0].workspace, "w2")

    def test_build_rows_keeps_inactive_selection(self):
        rows = _rows("c")
        self.assertEqual(rows[-1].pane_id, "c")
        self.assertIs(rows[-1].active, False)

    def test_build_rows_drops_closed_selection(self):
        self.assertNotIn("z", [r.pane_id for r in _rows("z")])


class RenderTest(unittest.TestCase):
    def test_render_highlights_selected(self):
        lines = render([_row("a"), _row("b")], "b", 80, 10, None, 3)
        self.assertEqual(lines[0], "LIVE · 2 active")
        self.assertEqual(lines[1], "")
        self.assertNotIn("\x1b[7m", lines[2] + lines[3])
        self.assertEqual(lines[4], "")
        self.assertTrue(lines[5].startswith("\x1b[7m"))
        self.assertTrue(lines[6].startswith("\x1b[7m"))
        self.assertEqual(display_width(lines[5]), 80)

    def test_header_counts_only_active_rows(self):
        lines = render([_row("a"), _row("b", active=False)], None, 80, 10, None, 3)
        self.assertEqual(lines[0], "LIVE \u00b7 1 active")

    def test_render_inactive_marker(self):
        lines = render([_row("a", active=False)], None, 80, 10, None, 3)
        self.assertTrue(lines[2].startswith("○"))

    def test_card_shows_agent_workspace_age_and_title(self):
        row = Row("a", "infra", "Upgrade Postgres", "muse", "1m", True)
        first, second = render([row], None, 40, 10, None, 3)[2:4]
        self.assertIn("Muse", first)
        self.assertIn("· infra", first)
        self.assertTrue(first.endswith("1m"))
        self.assertEqual(display_width(first), 40)
        self.assertEqual(second, "  Upgrade Postgres")

    def test_card_shows_tab_after_workspace(self):
        row = Row("a", "infra", "t", "claude", "1m", True, tab="db")
        self.assertIn("· infra › db", render([row], None, 40, 10, None, 3)[2])

    def test_render_empty_state(self):
        lines = render([], None, 80, 10, None, 3)
        self.assertTrue(any("No active sessions" in ln for ln in lines))

    def test_render_error_line(self):
        lines = render([_row()], None, 80, 10, "server down", 3)
        self.assertTrue(lines[-1].startswith("! server down"))

    def test_render_clips_to_width(self):
        lines = render([_row("a"), _row("b")], "a", 20, 10, "e" * 50, 3)
        self.assertTrue(all(display_width(ln) <= 20 for ln in lines))

    def test_render_limits_height(self):
        rows = [_row(str(i)) for i in range(20)]
        self.assertLessEqual(len(render(rows, None, 80, 5, "err", 3)), 5)


class WaitingRowsTest(unittest.TestCase):
    def test_waiting_rows_come_first_without_time_limit(self):
        active = [PaneActivity("b", 95.0)]
        rows = build_rows(active, PANES, LABELS, None, 100.0, waiting=frozenset({"c"}))
        self.assertEqual([r.pane_id for r in rows], ["c", "b"])
        self.assertTrue(rows[0].waiting)
        self.assertFalse(rows[1].waiting)

    def test_waiting_and_active_pane_listed_once(self):
        active = [PaneActivity("b", 95.0)]
        rows = build_rows(active, PANES, LABELS, None, 100.0, waiting=frozenset({"b"}))
        self.assertEqual([r.pane_id for r in rows], ["b"])
        self.assertTrue(rows[0].waiting)

    def test_header_counts_waiting_separately(self):
        rows = [Row("a", "WS", "t", "claude", "5s", True, waiting=True), _row("b")]
        lines = render(rows, None, 80, 10, None, 3)
        self.assertEqual(lines[0], "LIVE \u00b7 1 waiting \u00b7 1 active")
        self.assertIn("?", lines[2].split(" ")[0])


class DrawTextTest(unittest.TestCase):
    def test_full_width_row_not_followed_by_erase(self):
        out = draw_text(["x" * 20, "short"], 20)
        self.assertNotIn("x\x1b[K", out)
        self.assertIn("short\x1b[K", out)


class FakeClient:
    def __init__(self, failing=()):
        self.failing = set(failing)

    def list_panes(self):
        return [dict(PANES[k], agent_session={"agent": "claude"}) for k in ("a", "b")]

    def list_workspaces(self):
        return [{"workspace_id": "w1", "label": "WS"}]

    def list_tabs(self):
        return [{"tab_id": "w1:t1", "label": "backend"}]

    def read_pane(self, pane_id, fmt):
        if pane_id in self.failing:
            raise HerdrError("gone")
        return self.text

    text = "x"


class ScanTest(unittest.TestCase):
    def test_history_survives_one_failed_read(self):
        config = Config(2.0, 180.0, 0.5, ("claude",))
        tracker = ActivityTracker(180)
        client = FakeClient()
        scan(client, tracker, config, None, None, 0.0)
        client.text = "y"
        scan(client, tracker, config, None, None, 5.0)
        client.failing = {"a"}
        rows, failed = scan(client, tracker, config, None, None, 7.0)
        self.assertEqual(failed, 1)
        self.assertIn("a", [r.pane_id for r in rows])
        self.assertEqual(tracker.last_change("a"), 5.0)


class ParseClickTest(unittest.TestCase):
    def test_parse_click(self):
        self.assertEqual(parse_click(b"\x1b[<0;5;3M"), 2)
        self.assertIsNone(parse_click(b"\x1b[<0;5;3m"))
        self.assertIsNone(parse_click(b"x"))


class HandleInputTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.state = UiState(rows=[_row("a"), _row("b"), _row("c")], selected="a")

    def test_coalesced_press_release_selects_once(self):
        self.assertFalse(handle_input(b"\x1b[<0;5;6M\x1b[<0;5;6m", self.state, self.dir))
        self.assertEqual(self.state.selected, "b")
        self.assertEqual(read_selected(self.dir), "b")

    def test_repeated_arrows_move_by_count(self):
        handle_input(b"\x1b[B\x1b[B", self.state, self.dir)
        self.assertEqual(self.state.selected, "c")
        handle_input(b"\x1b[A\x1b[A\x1b[A", self.state, self.dir)
        self.assertEqual(self.state.selected, "a")

    def test_q_inside_chunk_quits(self):
        self.assertTrue(handle_input(b"\x1b[Bq", self.state, self.dir))

    def test_header_and_out_of_range_clicks_ignored(self):
        handle_input(b"\x1b[<0;5;1M\x1b[<0;5;5M\x1b[<0;5;12M", self.state, self.dir)
        self.assertEqual(self.state.selected, "a")
        self.assertIsNone(read_selected(self.dir))

    def test_wheel_then_click_still_selects(self):
        handle_input(b"\x1b[<64;5;3M\x1b[<0;5;10M", self.state, self.dir)
        self.assertEqual(self.state.selected, "c")
        self.assertEqual(read_selected(self.dir), "c")

    def test_enter_writes_highlight(self):
        handle_input(b"\x1b[B\r", self.state, self.dir)
        self.assertEqual(read_selected(self.dir), "b")

    def test_card_second_line_selects_and_separator_does_not(self):
        handle_input(b"\x1b[<0;5;7M", self.state, self.dir)
        self.assertEqual(self.state.selected, "b")
        handle_input(b"\x1b[<0;5;8M", self.state, self.dir)
        self.assertEqual(self.state.selected, "b")

    def test_arrows_move_highlight_without_showing(self):
        handle_input(b"\x1b[B", self.state, self.dir)
        self.assertEqual(self.state.selected, "b")
        self.assertIsNone(read_selected(self.dir))

    def test_g_jumps_to_highlighted_pane(self):
        jumped = []
        handle_input(b"\x1b[Bg", self.state, self.dir,
                     lambda pid: jumped.append(pid) or None)
        self.assertEqual(jumped, ["b"])
        self.assertEqual(read_selected(self.dir), "b")
        self.assertIsNone(self.state.error)

    def test_g_shows_jump_error(self):
        handle_input(b"g", self.state, self.dir, lambda pid: "Pane closed: a")
        self.assertEqual(self.state.error, "Pane closed: a")

    def test_g_without_selection_does_nothing(self):
        state = UiState(rows=[], selected=None)
        jumped = []
        handle_input(b"g", state, self.dir, jumped.append)
        self.assertEqual(jumped, [])


if __name__ == "__main__":
    unittest.main()


class ScanWaitingTest(unittest.TestCase):
    def test_scan_marks_question_screen_as_waiting(self):
        config = Config(2.0, 180.0, 0.5, ("claude",))
        client = FakeClient()
        client.text = "Pick one\n\u276f 1. Yes\n  2. No\n\nEnter to select \u00b7 Esc to cancel\n"
        rows, _ = scan(client, ActivityTracker(180), config, None, None, 0.0)
        self.assertEqual(sorted(r.pane_id for r in rows if r.waiting), ["a", "b"])


class FakeDetector:
    def __init__(self, kinds):
        self._kinds = kinds
        self.asked = None

    def kinds(self, pane_ids):
        self.asked = pane_ids
        return self._kinds


class ScanDetectorTest(unittest.TestCase):
    def test_detected_kind_overrides_herdr_label(self):
        config = Config(2.0, 180.0, 0.5, ())
        client = FakeClient()
        client.text = "Pick one\n❯ 1. Yes\n\nEnter to select\n"
        detector = FakeDetector({"b": "codex"})
        rows, _ = scan(client, ActivityTracker(180), config, None, None, 0.0, detector)
        agents = {r.pane_id: r.agent for r in rows}
        self.assertEqual(agents, {"a": "claude", "b": "codex"})
        self.assertEqual(detector.asked, ["a", "b"])

    def test_detected_kind_is_filtered_by_config(self):
        config = Config(2.0, 180.0, 0.5, ("claude",))
        client = FakeClient()
        client.text = "Pick one\n❯ 1. Yes\n\nEnter to select\n"
        rows, _ = scan(client, ActivityTracker(180), config, None, None, 0.0,
                       FakeDetector({"b": "codex"}))
        self.assertEqual([r.pane_id for r in rows], ["a"])
