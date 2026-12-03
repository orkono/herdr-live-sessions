import tempfile
import unittest
from pathlib import Path

from herdr_live.config import Config, load_config
from herdr_live.state import read_pidfile, read_selected, write_pidfile, write_selected


class ConfigTests(unittest.TestCase):
    def test_load_config_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(load_config(Path(d) / "nope.toml"), Config())

    def test_load_config_override(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text('active_window = 60\nagents = ["claude"]\n')
            cfg = load_config(p)
            self.assertEqual(cfg.active_window, 60.0)
            self.assertIsInstance(cfg.active_window, float)
            self.assertEqual(cfg.agents, ("claude",))
            self.assertEqual(cfg.scan_interval, 2.0)

    def test_load_config_bad_type(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.toml"
            p.write_text('scan_interval = "x"\n')
            with self.assertRaises(ValueError) as cm:
                load_config(p)
            self.assertIn("scan_interval", str(cm.exception))


class StateTests(unittest.TestCase):
    def test_selected_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(read_selected(Path(d)))
            write_selected(Path(d), "w1:p1")
            self.assertEqual(read_selected(Path(d)), "w1:p1")

    def test_pidfile_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(read_pidfile(Path(d), "list"))
            write_pidfile(Path(d), "list", 42, "w1:p1")
            self.assertEqual(read_pidfile(Path(d), "list"), (42, "w1:p1"))

    def test_pidfile_corrupt_is_none(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "list.pid.json").write_text("{oops")
            self.assertIsNone(read_pidfile(Path(d), "list"))


if __name__ == "__main__":
    unittest.main()
