import unittest

from herdr_live.activity import PaneActivity
from herdr_live.ansi import display_width
from herdr_live.list_ui import Row, build_rows, parse_click, render

PANES = {
    "a": {"pane_id": "a", "workspace_id": "w1", "terminal_title_stripped": "one",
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
        self.assertNotIn("\x1b[7m", lines[1])
        self.assertIn("\x1b[7m", lines[2])
        self.assertEqual(lines[0], "LIVE · 2 active")

    def test_render_inactive_marker(self):
        lines = render([_row("a", active=False)], None, 80, 10, None, 3)
        self.assertTrue(lines[1].startswith("○"))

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


class ParseClickTest(unittest.TestCase):
    def test_parse_click(self):
        self.assertEqual(parse_click(b"\x1b[<0;5;3M"), 2)
        self.assertIsNone(parse_click(b"\x1b[<0;5;3m"))
        self.assertIsNone(parse_click(b"x"))


if __name__ == "__main__":
    unittest.main()
