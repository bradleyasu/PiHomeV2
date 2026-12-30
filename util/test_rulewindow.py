"""venv/bin/python -m unittest util.test_rulewindow"""
import unittest
from datetime import datetime

from util import rulewindow as rw

# 2026-12-28 is a Monday.
MON, FRI, SAT, SUN = 28, 1, 2, 3


def at(day, hour, minute=0):
    month, year = (12, 2026) if day == MON else (1, 2027)
    return datetime(year, month, day, hour, minute)


class WindowTest(unittest.TestCase):
    def test_no_window_always(self):
        self.assertTrue(rw.in_window({}, at(SUN, 3)))
        self.assertEqual(rw.text({}), "")

    def test_between(self):
        r = {"hours": "between", "start": "07:00", "end": "09:30"}
        self.assertTrue(rw.in_window(r, at(MON, 7)))
        self.assertTrue(rw.in_window(r, at(MON, 9, 29)))
        self.assertFalse(rw.in_window(r, at(MON, 9, 30)))
        self.assertFalse(rw.in_window(r, at(MON, 6, 59)))
        self.assertEqual(rw.text(r), " between 7:00 AM and 9:30 AM")

    def test_days(self):
        wd = {"days": "weekdays"}
        self.assertTrue(rw.in_window(wd, at(FRI, 12)))
        self.assertFalse(rw.in_window(wd, at(SAT, 12)))
        self.assertTrue(rw.in_window({"days": "weekends"}, at(SUN, 12)))
        self.assertEqual(rw.text(wd), " on weekdays")

    def test_past_midnight_belongs_to_the_start_day(self):
        r = {"days": "weekdays", "hours": "between", "start": "22:00", "end": "01:00"}
        self.assertTrue(rw.in_window(r, at(FRI, 23)))
        self.assertTrue(rw.in_window(r, at(SAT, 0, 30)))      # Friday night's window
        self.assertFalse(rw.in_window(r, at(SAT, 23)))
        self.assertFalse(rw.in_window(r, at(MON, 0, 30)))     # Sunday night's
        self.assertFalse(rw.in_window(r, at(FRI, 12)))
        self.assertEqual(rw.text(r), " on weekdays between 10:00 PM and 1:00 AM")

    def test_normalize(self):
        r = {"days": "Weekdays", "hours": "between", "start": "7am", "end": "5:30 pm"}
        self.assertIsNone(rw.normalize(r))
        self.assertEqual(r, {"days": "weekdays", "hours": "between", "start": "07:00", "end": "17:30"})
        r = {"days": "daily", "hours": "", "start": "7am", "end": "9am"}
        self.assertIsNone(rw.normalize(r))
        self.assertEqual(r, {})
        for bad in ({"days": "mondays"}, {"hours": "often"}, {"hours": "between", "start": "7am"},
                    {"hours": "between", "start": "soon", "end": "9am"},
                    {"hours": "between", "start": "9am", "end": "09:00"}):
            self.assertIsNotNone(rw.normalize(dict(bad)), bad)

    def test_mentions_and_copy(self):
        self.assertFalse(rw.mentions({"route": "87"}))
        self.assertTrue(rw.mentions({"hours": ""}))
        r = rw.copy_from({"days": "weekends", "x": 1}, {"route": "87"})
        self.assertEqual(r, {"route": "87", "days": "weekends"})

    def test_definition(self):
        d = rw.definition()
        self.assertEqual(list(d), ["days", "hours", "start", "end"])
        self.assertEqual(d["start"]["show_if"], {"hours": ["between"]})


if __name__ == "__main__":
    unittest.main()
