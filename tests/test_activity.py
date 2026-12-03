import unittest

from herdr_live.activity import ActivityTracker, PaneActivity, format_age


class ActivityTrackerTests(unittest.TestCase):
    def test_first_sight_is_not_active(self):
        t = ActivityTracker(180)
        t.update({"a": "x"}, 0)
        self.assertEqual(t.active(0), [])

    def test_change_marks_active(self):
        t = ActivityTracker(180)
        t.update({"a": "x"}, 0)
        t.update({"a": "y"}, 5)
        self.assertEqual(t.active(5), [PaneActivity("a", 5)])

    def test_unchanged_stays_inactive(self):
        t = ActivityTracker(180)
        t.update({"a": "x"}, 0)
        t.update({"a": "x"}, 5)
        self.assertEqual(t.active(5), [])

    def test_expires_after_window(self):
        t = ActivityTracker(180)
        t.update({"a": "x"}, 0)
        t.update({"a": "y"}, 5)
        self.assertNotEqual(t.active(184), [])
        self.assertNotEqual(t.active(185), [])
        self.assertEqual(t.active(186), [])

    def test_removed_pane_forgotten(self):
        t = ActivityTracker(180)
        t.update({"a": "x"}, 0)
        t.update({"a": "y"}, 5)
        t.update({}, 6)
        self.assertEqual(t.active(6), [])
        self.assertIsNone(t.last_change("a"))

    def test_kept_id_retains_history_when_read_failed(self):
        t = ActivityTracker(180)
        t.update({"a": "x"}, 0)
        t.update({"a": "y"}, 5)
        t.update({}, 10, keep=frozenset({"a"}))
        self.assertEqual(t.active(10), [PaneActivity("a", 5)])
        t.update({"a": "y"}, 12)
        self.assertEqual(t.last_change("a"), 5)
        t.update({"a": "z"}, 14)
        self.assertEqual(t.last_change("a"), 14)

    def test_kept_id_keeps_hash_so_same_content_is_not_a_change(self):
        t = ActivityTracker(180)
        t.update({"a": "x"}, 0)
        t.update({}, 1, keep=frozenset({"a"}))
        t.update({"a": "x"}, 2)
        self.assertEqual(t.active(2), [])

    def test_newest_first(self):
        t = ActivityTracker(180)
        t.update({"a": "x", "b": "x"}, 0)
        t.update({"a": "y", "b": "x"}, 5)
        t.update({"a": "y", "b": "z"}, 7)
        self.assertEqual([p.pane_id for p in t.active(8)], ["b", "a"])

    def test_format_age(self):
        self.assertEqual(format_age(12.9), "12s")
        self.assertEqual(format_age(185), "3m")
        self.assertEqual(format_age(7300), "2h")


if __name__ == "__main__":
    unittest.main()
