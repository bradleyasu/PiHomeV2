"""Headless tests for the Timers home widget mapping.

Run:  venv/bin/python -m unittest screens.Timers.tests.test_widget
"""

import unittest

from screens.Timers.widgets.timer_widget import timer_chip
from util.homewidgets import STATUS_OK, chip_content


class TestTimerChip(unittest.TestCase):
    def test_none_running(self):
        self.assertEqual(timer_chip([])["caption"], "No timers running")
        self.assertEqual(timer_chip([("Old", 0, 60)])["caption"], "No timers running")

    def test_soonest_wins(self):
        c = timer_chip([("Pasta", 272, 600), ("Eggs", 30, 300)])
        self.assertEqual((c["key"], c["caption"], c["percent"], c["tone"]),
                         ("TIMER +1", "0:30 - Eggs", 90, "warn"))

    def test_hours_and_round_up(self):
        c = timer_chip([("Roast", 3725.2, 7200)])
        self.assertEqual((c["key"], c["caption"], c["tone"]), ("TIMER", "1:02:06 - Roast", "accent"))
        self.assertEqual(timer_chip([("", 0.2, 10)])["caption"], "0:01")

    def test_renders_through_template(self):
        c = chip_content("progress", STATUS_OK, timer_chip([("Pasta", 300, 600)]))
        self.assertEqual((c["value"], c["progress"]), ("5:00 - Pasta", 0.5))


if __name__ == "__main__":
    unittest.main()
