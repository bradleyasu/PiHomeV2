"""venv/bin/python -m unittest screens.Automations.tests.test_schedulemodel"""
import os
import time
import unittest
from datetime import datetime, timedelta

from screens.Automations import schedulemodel as sm

LAT, LON = 40.44, -79.99


def at(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi).astimezone()


class ScheduleTest(unittest.TestCase):
    def setUp(self):
        self._tz = os.environ.get("TZ")
        os.environ["TZ"] = "America/New_York"
        time.tzset()

    def tearDown(self):
        if self._tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self._tz
        time.tzset()

    def test_parse_time(self):
        self.assertEqual(sm.parse_time("22:00"), (22, 0))
        self.assertEqual(sm.parse_time("7:30 pm"), (19, 30))
        self.assertEqual(sm.parse_time("12am"), (0, 0))
        self.assertEqual(sm.parse_time("12:15 PM"), (12, 15))
        self.assertEqual(sm.parse_time("0730"), (7, 30))
        self.assertIsNone(sm.parse_time("25:00"))
        self.assertIsNone(sm.parse_time("13pm"))
        self.assertIsNone(sm.parse_time("soon"))

    def test_days(self):
        wed = at(2026, 12, 16, 9, 0).date()
        sat = at(2026, 12, 19, 9, 0).date()
        self.assertTrue(sm.runs_on("weekdays", wed))
        self.assertFalse(sm.runs_on("weekdays", sat))
        self.assertTrue(sm.runs_on("weekends", sat))
        self.assertTrue(sm.runs_on("wed", wed))
        self.assertFalse(sm.runs_on("thu", wed))

    def test_fires_once_in_the_window(self):
        rule = {"at": "time", "time": "22:00", "days": "daily", "last_fired": None}
        self.assertIsNone(sm.is_due(rule, at(2026, 12, 16, 21, 59)))
        due = sm.is_due(rule, at(2026, 12, 16, 22, 0))
        self.assertEqual((due.hour, due.minute), (22, 0))
        rule["last_fired"] = at(2026, 12, 16, 22, 0).timestamp() + 5
        self.assertIsNone(sm.is_due(rule, at(2026, 12, 16, 22, 1)))
        rule["last_fired"] = None
        self.assertIsNone(sm.is_due(rule, at(2026, 12, 16, 22, 6)))      # past the grace

    def test_sunset_offset(self):
        rule = {"at": "sunset", "offset": -30, "days": "daily"}
        due = sm.due_on(rule, at(2026, 12, 16, 0, 0).date(), LAT, LON)
        self.assertLessEqual(abs((due.hour * 60 + due.minute) - (16 * 60 + 25)), 4)
        self.assertIsNone(sm.due_on(rule, at(2026, 12, 16, 0, 0).date(), 0, 0))

    def test_next_due_skips_to_the_right_day(self):
        rule = {"at": "time", "time": "08:00", "days": "sat"}
        nxt = sm.next_due(rule, at(2026, 12, 16, 9, 0))
        self.assertEqual(nxt.date().isoformat(), "2026-12-19")

    def test_describe_and_validate(self):
        r = {"at": "time", "time": "10pm", "days": "weekdays"}
        self.assertIsNone(sm.validate(r))
        self.assertEqual(r["time"], "22:00")
        self.assertEqual(sm.describe(r), "It's 10:00 PM on a weekday")
        self.assertEqual(sm.describe({"at": "sunset", "offset": "-30", "days": "daily"}),
                         "It's 30 min before sunset")
        self.assertEqual(sm.describe({"at": "sunrise", "offset": 60, "days": "sat"}),
                         "It's 1 hour after sunrise on a Saturday")
        self.assertEqual(sm.describe({"at": "sunrise", "days": "daily"}), "It's sunrise")
        self.assertIsNotNone(sm.validate({"at": "time", "time": "later"}))
        self.assertIsNotNone(sm.validate({"at": "noon"}))


if __name__ == "__main__":
    unittest.main()
