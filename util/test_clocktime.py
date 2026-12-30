"""venv/bin/python -m unittest util.test_clocktime"""
import unittest

from util import clocktime as ct


class ClockTimeTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(ct.parse_time("7:30 pm"), (19, 30))
        self.assertEqual(ct.parse_time("0730"), (7, 30))
        self.assertEqual(ct.parse_time("12am"), (0, 0))
        self.assertIsNone(ct.parse_time("25:00"))
        self.assertIsNone(ct.parse_time("soon"))

    def test_minutes_and_text(self):
        self.assertEqual(ct.minutes("7:05 am"), 425)
        self.assertIsNone(ct.minutes(""))
        self.assertEqual(ct.clock_text(0, 5), "12:05 AM")
        self.assertEqual(ct.clock_text(17, 30), "5:30 PM")


if __name__ == "__main__":
    unittest.main()
