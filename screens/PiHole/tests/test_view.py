"""Headless tests for the Pi-hole view model: python3 screens/PiHole/tests/test_view.py"""

import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

from screens.PiHole import phview as v  # noqa: E402

SUMMARY = {"queries": {"total": 225991, "blocked": 4344, "percent_blocked": 1.92, "cached": 208622},
           "clients": {"active": 31}, "gravity": {"domains_being_blocked": 953356}}


class ViewTest(unittest.TestCase):
    def test_stats_v6(self):
        st = v.stats(SUMMARY)
        tiles = v.stat_tiles(st)
        self.assertEqual(tiles[0][1], "225,991")
        self.assertEqual(tiles[1][1], "1.9%")
        self.assertEqual(tiles[1][2], "4,344 queries")
        self.assertEqual(tiles[2][1], "92%")
        self.assertEqual(tiles[3][1], "31")
        self.assertEqual(v.num(st["listed"]), "953,356")

    def test_stats_v5_and_missing(self):
        st = v.stats({"ads_blocked_today": 5, "domains_being_blocked": 9, "unique_clients": 2})
        self.assertEqual(st["blocked"], 5)
        self.assertEqual(v.stat_tiles(v.stats({}))[0][1], "--")

    def test_blocking_state(self):
        self.assertEqual(v.blocking_state({"blocking": "enabled", "timer": None}), ("on", None))
        self.assertEqual(v.blocking_state({"blocking": "disabled", "timer": 251.6}), ("paused", 252))
        self.assertEqual(v.blocking_state({"blocking": False}), ("paused", None))
        self.assertEqual(v.blocking_state({}), ("unknown", None))

    def test_status_and_clock(self):
        self.assertEqual(v.status("on", None), ("Blocking", "good"))
        self.assertEqual(v.status("paused", 252), ("Paused, 4:12 left", "warn"))
        self.assertEqual(v.status("paused", None), ("Paused", "warn"))
        self.assertEqual(v.status("on", None, reachable=False)[1], "danger")
        self.assertEqual(v.clock(3725), "1:02:05")
        self.assertEqual(v.length(300), "5 min")
        self.assertEqual(v.length(5400), "1 hr 30 min")

    def test_hourly(self):
        base = 1797339600  # on the hour (divisible by 3600)
        hist = [{"timestamp": base + i * 600, "blocked": 1, "total": 10} for i in range(12)]
        rows = v.hourly(hist)
        self.assertEqual([(b, t) for _, b, t in rows], [(6, 60), (6, 60)])
        self.assertTrue(v.busiest(rows).startswith("busiest 6 at "))

    def test_hour_name(self):
        self.assertEqual(v.hour_name(datetime.datetime(2026, 1, 1, 0)), "12am")
        self.assertEqual(v.hour_name(datetime.datetime(2026, 1, 1, 13)), "1pm")

    def test_recent_rows_dedupe_newest_first(self):
        qs = [{"domain": "a.com", "time": 100, "client": {"name": "tv.lan"}},
              {"domain": "b.com", "time": 200, "client": {"ip": "1.2.3.4"}},
              {"domain": "a.com", "time": 300, "client": {"name": "phone.lan"}}]
        rows = v.recent_rows(qs, now=330, allowed={"b.com"})
        self.assertEqual([r["domain"] for r in rows], ["a.com", "b.com"])
        self.assertEqual(rows[0]["sub"], "phone, just now")
        self.assertEqual(rows[1]["sub"], "1.2.3.4, 2 min ago")
        self.assertTrue(rows[1]["allowed"])

    def test_devices_merge(self):
        rows = v.device_rows([{"name": "wemo.lan", "count": 5}, {"name": "wemo.lan", "count": 5},
                              {"ip": "10.0.0.2", "count": 4}])
        self.assertEqual(rows[0]["name"], "wemo")
        self.assertEqual(rows[0]["count"], "10")
        self.assertAlmostEqual(rows[1]["frac"], 0.4)

    def test_top_rows(self):
        rows = v.top_rows([{"domain": "x", "count": 10}, {"domain": "y", "count": 5}])
        self.assertEqual(rows[1]["frac"], 0.5)

    def test_allow_sub_and_due(self):
        qs = [{"domain": "x", "time": 0, "client": {"name": "tv"}}]
        self.assertEqual(v.allow_sub("x", qs, 120), "Blocked 2 min ago, from tv")
        self.assertEqual(v.allow_sub("y", qs, 120), "Blocked recently")
        self.assertEqual(v.due({"a": 10, "b": 99}, 50), [("a", 10)])

    def test_is_enabled(self):
        self.assertFalse(v.is_enabled("0"))
        self.assertTrue(v.is_enabled("1"))
        self.assertFalse(v.is_enabled(None))


if __name__ == "__main__":
    unittest.main()
