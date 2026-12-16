"""Headless tests for the Themes screen's model.

    python3 screens/ThemeScreen/tests/test_view.py
"""

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))

from screens.ThemeScreen import themeview as v  # noqa: E402

THEMES = os.path.abspath(os.path.join(HERE, "..", "themes"))


class TestThemes(unittest.TestCase):
    def test_default_first_and_all_complete(self):
        themes = v.load_themes(True, THEMES)
        self.assertEqual(themes[0]["name"], "default")
        self.assertGreaterEqual(len(themes), 12)
        for t in themes:
            self.assertEqual(t["missing"], 0, t["name"])

    def test_names(self):
        self.assertEqual(v.display_name("crt_terminal"), "CRT Terminal")
        self.assertEqual(v.display_name("y2k"), "Y2K")
        self.assertEqual(v.display_name("kyoto_morning"), "Kyoto Morning")

    def test_modes_differ(self):
        dark = v.load_themes(True, THEMES)[0]["colors"]["bg"]
        light = v.load_themes(False, THEMES)[0]["colors"]["bg"]
        self.assertLess(sum(dark[:3]), sum(light[:3]))

    def test_hex(self):
        self.assertEqual(v.hex_rgba("#FF0000"), [1.0, 0.0, 0.0, 1.0])
        self.assertEqual(v.hex_rgba("#zz12"), v.hex_rgba(v.FALLBACK))

    def test_step_wraps(self):
        themes = [{}, {}, {}]
        self.assertEqual(v.step(themes, 2, 1), 0)
        self.assertEqual(v.step(themes, 0, -1), 2)
        self.assertEqual(v.step([], 0, 1), 0)

    def test_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "theme.ini")
            v.apply_theme("nord", out, THEMES)
            self.assertIn("#2E3440", open(out).read())
            with self.assertRaises(FileNotFoundError):
                v.apply_theme("nope", out, THEMES)


if __name__ == "__main__":
    unittest.main()
