import unittest

from herdr_live.ansi import clip, display_width


class AnsiTests(unittest.TestCase):
    def test_clip_plain(self):
        self.assertEqual(clip("abcdef", 3), "abc")

    def test_clip_keeps_colour(self):
        self.assertEqual(clip("\x1b[31mabcdef\x1b[0m", 2), "\x1b[31mab\x1b[0m")

    def test_clip_wide_chars(self):
        self.assertEqual(clip("日本語", 5), "日本")
        self.assertLessEqual(display_width(clip("日本語abc", 5)), 5)
        self.assertEqual(display_width("çğış"), 4)
        self.assertEqual(display_width("✳ a"), 3)

    def test_clip_shorter_than_width(self):
        self.assertEqual(clip("ab", 10), "ab")

    def test_display_width_ignores_escapes(self):
        self.assertEqual(display_width("\x1b[38;2;1;2;3mhi\x1b[0m"), 2)

    def test_clip_strips_cr(self):
        self.assertEqual(clip("ab\r", 10), "ab")


if __name__ == "__main__":
    unittest.main()
