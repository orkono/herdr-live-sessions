import unittest

from herdr_live.agents import coloured, display_name


class AgentNameTest(unittest.TestCase):
    def test_known_kinds(self):
        self.assertEqual(display_name("claude"), "Claude")
        self.assertEqual(display_name("muse"), "Muse")
        self.assertEqual(display_name("opencode"), "OpenCode")

    def test_unknown_kind_is_capitalised(self):
        self.assertEqual(display_name("newbot"), "Newbot")
        self.assertEqual(display_name(""), "?")

    def test_coloured_resets_bold_and_colour(self):
        self.assertTrue(coloured("claude").endswith("Claude\x1b[22;39m"))
        self.assertIn("38;5;", coloured("claude"))
        self.assertNotIn("38;5;", coloured("newbot"))
