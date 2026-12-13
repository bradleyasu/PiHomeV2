"""Headless tests for the PRT Home chip.  venv/bin/python -m unittest screens.Bus.tests.test_widget"""

import unittest

from screens.Bus.tests.test_prtboard import HOME, NOW, STOPS, prd
from screens.Bus.widgets.departures_widget import departures_chip, should_fetch


class ChipTest(unittest.TestCase):
    def test_leave_in(self):
        c = departures_chip([prd("87", 10, "1", des="LAWRENCEVILLE")], STOPS, *HOME, NOW, NOW - 30)
        self.assertEqual(c, {"key": "87 to Lawrenceville", "value": "Leave in 8 min", "tone": "good"})

    def test_leave_now_delayed_and_stale(self):
        c = departures_chip([prd("71A", 2, "1", dly=True)], STOPS, *HOME, NOW, NOW - 30)
        self.assertEqual((c["value"], c["tone"]), ("Leave now", "warn"))
        c = departures_chip([prd("71A", 9, "1")], STOPS, *HOME, NOW, NOW - 900)
        self.assertEqual(c["tone"], "default")

    def test_nothing_catchable_or_no_data(self):
        self.assertEqual(departures_chip([prd("1", 3, "2")], STOPS, *HOME, NOW, NOW)["value"], "No buses soon")
        self.assertEqual(departures_chip([], STOPS, *HOME, NOW, None)["value"], "--")

    def test_should_fetch(self):
        self.assertTrue(should_fetch(200, 8))
        self.assertFalse(should_fetch(60, 8))
        self.assertFalse(should_fetch(9999, 3))


if __name__ == "__main__":
    unittest.main()
