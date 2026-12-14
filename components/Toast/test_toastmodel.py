"""Headless tests for the toast stacking rules: venv/bin/python -m unittest components.Toast.test_toastmodel"""

import unittest

from components.Toast.toastmodel import (
    ToastQueue, ToastSpec, ascii_text, normalize_level, normalize_timeout, TONE_ICONS,
)


class LevelTest(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(normalize_level("warn"), "warning")
        self.assertEqual(normalize_level("WARNING"), "warning")
        self.assertEqual(normalize_level("danger"), "error")
        self.assertEqual(normalize_level("done"), "success")
        self.assertEqual(normalize_level("default"), "info")

    def test_unknown_is_info(self):
        self.assertEqual(normalize_level("purple"), "info")
        self.assertEqual(normalize_level(None), "info")

    def test_every_tone_has_an_icon(self):
        for tone in set(normalize_level(x) for x in ("info", "warn", "error", "success")):
            self.assertIn(tone, TONE_ICONS)


class TextTest(unittest.TestCase):
    def test_typography_becomes_ascii(self):
        self.assertEqual(ascii_text("Saved — done…"), "Saved - done...")
        self.assertEqual(ascii_text("“Hi” → there"), '"Hi" -> there')

    def test_other_characters_drop(self):
        self.assertEqual(ascii_text("Café ☕ open"), "Caf open")

    def test_whitespace_collapses(self):
        self.assertEqual(ascii_text("  two\nlines  "), "two lines")

    def test_timeout(self):
        self.assertEqual(normalize_timeout("3"), 3.0)
        self.assertEqual(normalize_timeout(-1), 0.0)
        self.assertEqual(normalize_timeout("soon"), 5.0)


class QueueTest(unittest.TestCase):
    def test_newest_first(self):
        q = ToastQueue()
        a, b = ToastSpec("a"), ToastSpec("b")
        q.push(a); q.push(b)
        self.assertIs(q.front, b)
        self.assertEqual(q.depth(a.key), 1)

    def test_limit_drops_oldest(self):
        q = ToastQueue(limit=3)
        specs = [ToastSpec(str(i)) for i in range(4)]
        for s in specs[:3]:
            q.push(s)
        shown, dropped = q.push(specs[3])
        self.assertIs(shown, specs[3])
        self.assertEqual(dropped, [specs[0]])
        self.assertEqual(len(q), 3)

    def test_repeat_bumps_count_and_comes_forward(self):
        q = ToastQueue()
        first = ToastSpec("Already fired there!")
        q.push(first); q.push(ToastSpec("other"))
        shown, dropped = q.push(ToastSpec("Already fired there!", timeout=2))
        self.assertIs(shown, first)
        self.assertEqual(first.count, 2)
        self.assertEqual(first.timeout, 2)
        self.assertIs(q.front, first)
        self.assertEqual(dropped, [])
        self.assertEqual(len(q), 2)

    def test_same_text_other_tone_is_separate(self):
        q = ToastQueue()
        q.push(ToastSpec("Saved", "info"))
        shown, _ = q.push(ToastSpec("Saved", "error"))
        self.assertEqual(shown.count, 1)
        self.assertEqual(len(q), 2)

    def test_remove(self):
        q = ToastQueue()
        a = ToastSpec("a"); q.push(a)
        self.assertTrue(q.remove(a.key))
        self.assertFalse(q.remove(a.key))
        self.assertIsNone(q.front)


if __name__ == "__main__":
    unittest.main()
