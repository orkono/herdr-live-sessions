import unittest

from herdr_live.ansi import display_width
from herdr_live.viewer import frame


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


if __name__ == "__main__":
    unittest.main()
