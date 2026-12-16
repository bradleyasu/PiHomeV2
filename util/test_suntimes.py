"""venv/bin/python -m unittest util.test_suntimes"""
import os
import time
import unittest
from datetime import date

from util.suntimes import sun_time


class SunTest(unittest.TestCase):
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

    def near(self, got, hh, mm, slack=4):
        mins = got.hour * 60 + got.minute
        self.assertLessEqual(abs(mins - (hh * 60 + mm)), slack, got)

    def test_pittsburgh_december(self):
        # Pittsburgh, 2026-12-16: sunrise about 7:36 AM, sunset about 4:55 PM EST
        d = date(2026, 12, 16)
        self.near(sun_time(d, 40.44, -79.99, True), 7, 36)
        self.near(sun_time(d, 40.44, -79.99, False), 16, 55)

    def test_pittsburgh_june(self):
        # 2026-06-21: about 5:50 AM and 8:53 PM EDT
        d = date(2026, 6, 21)
        self.near(sun_time(d, 40.44, -79.99, True), 5, 50)
        self.near(sun_time(d, 40.44, -79.99, False), 20, 53)

    def test_unset_and_polar(self):
        self.assertIsNone(sun_time(date(2026, 1, 1), 0, 0))
        self.assertIsNone(sun_time(date(2026, 6, 21), 78.2, 15.6, True))   # Svalbard, midnight sun


if __name__ == "__main__":
    unittest.main()
