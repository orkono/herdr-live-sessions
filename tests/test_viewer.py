import unittest
from pathlib import Path
from unittest import mock

from herdr_live.ansi import display_width
from herdr_live.herdr import HerdrError
from herdr_live.viewer import (
    BUTTON, _HeaderCache, _read_or_message, _safe_selected, button_clicked, frame, wants_jump,
)


class FrameTests(unittest.TestCase):
    def test_frame_respects_size(self):
        body = "\n".join(f"line{i:02d}" + "x" * 200 for i in range(50))
        out = frame("hdr", body, None, 40, 10)
        lines = out[len("\x1b[H"):-len("\x1b[J")].split("\r\n")
        body_lines = lines[1:]
        self.assertEqual(len(body_lines), 9)
        for ln in body_lines:
            self.assertLessEqual(display_width(ln), 40)
        self.assertIn("line49", body_lines[-1])

    def test_frame_for_missing_pane(self):
        out = frame("hdr", None, "Pane closed: w1:p1", 40, 10)
        self.assertIn("Pane closed: w1:p1", out)

    def test_frame_starts_home_and_clears(self):
        out = frame("hdr", "a\nb", None, 40, 10)
        self.assertTrue(out.startswith("\x1b[H"))
        self.assertTrue(out.endswith("\x1b[J"))

    def test_full_width_line_not_followed_by_erase(self):
        out = frame("hdr", "x" * 200 + "\nshort", None, 40, 10)
        lines = out[len("\x1b[H"):-len("\x1b[J")].split("\r\n")
        self.assertFalse(lines[1].endswith("\x1b[K"))
        self.assertTrue(lines[2].endswith("\x1b[K"))

    def _lines(self, out):
        return out[len("\x1b[H"):-len("\x1b[J")].split("\r\n")

    def test_button_on_second_bar_row_at_left(self):
        lines = self._lines(frame("w1 · title", "a\nb", None, 40, 10, BUTTON))
        self.assertIn("w1 · title", lines[0])
        self.assertEqual(display_width(lines[0]), 40)
        self.assertTrue(lines[1].startswith("\x1b[0;1;30;43m" + BUTTON))
        self.assertEqual(display_width(lines[1]), 40)
        self.assertEqual(lines[2:], ["a\x1b[K", "b\x1b[K"])

    def test_long_header_keeps_full_width_and_button(self):
        lines = self._lines(frame("h" * 100, "a", None, 40, 10, BUTTON))
        self.assertEqual(display_width(lines[0]), 40)
        self.assertIn(BUTTON, lines[1])

    def test_button_dropped_when_too_narrow(self):
        out = frame("hdr", "a", None, len(BUTTON), 10, BUTTON)
        self.assertNotIn(BUTTON, out)

    def test_full_width_header_not_followed_by_erase(self):
        out = frame("h" * 100, "a", None, 40, 10)
        header = out[len("\x1b[H"):].split("\r\n")[0]
        self.assertFalse(header.endswith("\x1b[K"))


class FakeClient:
    def __init__(self, panes=(), read_error=None, list_error=None):
        self.panes = list(panes)
        self.read_error = read_error
        self.list_error = list_error
        self.list_calls = 0

    def read_pane(self, pane_id, fmt):
        if self.read_error:
            raise self.read_error
        return "screen"

    def list_panes(self):
        self.list_calls += 1
        if self.list_error:
            raise self.list_error
        return [{"pane_id": p, "workspace_id": "w1",
                 "terminal_title_stripped": "t"} for p in self.panes]

    def list_workspaces(self):
        return [{"workspace_id": "w1", "label": "WS"}]


class ReadOrMessageTests(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(_read_or_message(FakeClient(), "a"), ("screen", None))

    def test_pane_gone(self):
        client = FakeClient(panes=["b"], read_error=HerdrError("boom"))
        self.assertEqual(_read_or_message(client, "a"), (None, "Pane closed: a"))

    def test_pane_still_listed(self):
        client = FakeClient(panes=["a"], read_error=HerdrError("boom"))
        self.assertEqual(_read_or_message(client, "a"), (None, "! boom"))


class HeaderCacheTests(unittest.TestCase):
    def test_refresh_at_most_every_five_seconds(self):
        client = FakeClient(panes=["a"])
        cache = _HeaderCache(client)
        self.assertEqual(cache.get("a", 100.0), "WS \u00b7 t")
        cache.get("a", 103.0)
        self.assertEqual(client.list_calls, 1)
        cache.get("a", 105.0)
        self.assertEqual(client.list_calls, 2)

    def test_refresh_immediately_on_selection_change(self):
        client = FakeClient(panes=["a", "b"])
        cache = _HeaderCache(client)
        cache.get("a", 100.0)
        cache.get("b", 100.5)
        self.assertEqual(client.list_calls, 2)


class SafeSelectedTests(unittest.TestCase):
    def test_oserror_becomes_message(self):
        with mock.patch("herdr_live.viewer.read_selected", side_effect=OSError("denied")):
            self.assertEqual(_safe_selected(Path("/x")), (None, "! denied"))

    def test_value_passes_through(self):
        with mock.patch("herdr_live.viewer.read_selected", return_value="a"):
            self.assertEqual(_safe_selected(Path("/x")), ("a", None))


if __name__ == "__main__":
    unittest.main()


class ButtonClickTest(unittest.TestCase):
    def test_click_on_button(self):
        self.assertTrue(button_clicked(b"\x1b[<0;1;2M", 40))
        self.assertTrue(button_clicked(f"\x1b[<0;{len(BUTTON)};2M".encode(), 40))

    def test_click_beside_button_or_on_other_rows(self):
        self.assertFalse(button_clicked(f"\x1b[<0;{len(BUTTON) + 1};2M".encode(), 40))
        self.assertFalse(button_clicked(b"\x1b[<0;3;1M", 40))
        self.assertFalse(button_clicked(b"\x1b[<0;3;3M", 40))

    def test_release_and_wheel_ignored(self):
        self.assertFalse(button_clicked(b"\x1b[<0;3;2m", 40))
        self.assertFalse(button_clicked(b"\x1b[<64;3;2M", 40))

    def test_wants_jump(self):
        self.assertTrue(wants_jump(b"g", 40))
        self.assertTrue(wants_jump(b"\x1b[<0;3;2M\x1b[<0;3;2m", 40))
        self.assertFalse(wants_jump(b"\x1b[<0;30;2M", 40))
        self.assertFalse(wants_jump(b"x", 40))
