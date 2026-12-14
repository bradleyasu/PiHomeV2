"""Headless tests for the Emporia home widget mapping.

Run:  venv/bin/python -m unittest screens.EmporiumPower.tests.test_widget
"""

import datetime
import unittest

from screens.EmporiumPower.widgets.power_widget import (
    bill_chip, history_chip, panel_chip, power_chip, spark_points, today_chip)
from util.homewidgets import STATUS_OK, chip_content, panel_content


class TestPowerChip(unittest.TestCase):
    def test_not_polled_yet(self):
        self.assertEqual(power_chip({"ok": False})["value"], "--")
        self.assertEqual(power_chip({})["value"], "--")

    def test_watts_and_kilowatts(self):
        c = power_chip({"ok": True, "home_watts": 845.6})
        self.assertEqual((c["value"], c["unit"]), ("846", "W now"))
        c = power_chip({"ok": True, "home_watts": 1234.0})
        self.assertEqual((c["value"], c["unit"]), ("1.2", "kW now"))

    def test_bad_value(self):
        self.assertEqual(power_chip({"ok": True, "home_watts": "x"})["value"], "0")

    def test_renders_through_template(self):
        c = chip_content("stat", STATUS_OK, power_chip({"ok": True, "home_watts": 3400}))
        self.assertEqual((c["key"], c["value"]), ("POWER", "3.4 kW now"))


class TestPowerExtras(unittest.TestCase):
    def test_spark_buckets_last_hour(self):
        hist = [(1000 - 4000, 900), (1000 - 3500, 100), (1000 - 3400, 300), (1000 - 1700, 500), (1000 - 10, 700)]
        self.assertEqual(spark_points(hist, 1000), [200.0, 500.0, 700.0])

    def test_chip_spark_and_rows(self):
        snap = {"ok": True, "home_watts": 6400, "history": [(t, 1000 + t) for t in range(1, 3600, 300)],
                "rows": [{"name": "Dryer", "watts": 4200.0}, {"name": "Fridge", "watts": 150.4}]}
        c = power_chip(snap, now=3600)
        self.assertEqual((len(c["spark"]), c["spark_label"]), (12, "1 hr"))
        self.assertEqual(c["rows"], [{"label": "Dryer", "value": "4.2 kW"}, {"label": "Fridge", "value": "150 W"}])
        self.assertNotIn("spark", power_chip({"ok": True, "home_watts": 5, "history": [(3590, 5)]}, now=3600))


class TestHistoryChip(unittest.TestCase):
    def test_bars_for_last_hour(self):
        snap = {"ok": True, "home_watts": 6400, "history": [(t, 1000 + t) for t in range(1, 3600, 60)],
                "rows": [{"name": "Dryer", "watts": 4200.0}]}
        c = history_chip(snap, now=3600)
        self.assertEqual((c["key"], c["value"], len(c["bars"])), ("WHOLE HOME - LAST HOUR", "6.4 kW", 20))
        self.assertEqual(c["rows"][0]["label"], "Dryer")
        self.assertLess(c["bars"][0], c["bars"][-1])

    def test_not_polled(self):
        c = history_chip({"ok": False})
        self.assertEqual((c["value"], "bars" in c), ("--", False))
        c = chip_content("bars", STATUS_OK, history_chip({"ok": True, "home_watts": 800, "history": []}, now=10))
        self.assertEqual((c["graphic"], c["value"]), (None, "800 W"))



SNAP = {
    "ok": True, "home_watts": 1347.5, "billing_start_day": 1,
    "rows": [{"key": ("g", "12"), "name": "Kitchen", "watts": 797},
             {"key": ("g", "Balance"), "name": "Balance", "watts": 212},
             {"key": ("g", "7"), "name": "Dishwasher", "watts": 0}],
    "cost": {"today": 5.06, "month": 117.5, "projected": 260.19, "rate_cents": 27.5},
    "today_by_key": {("g", "7"): {"kwh": 4.8, "cost": 1.32}, ("g", "12"): {"kwh": 1.2, "cost": 0.33}},
    "month_by_key": {("g", "7"): 23.34, ("g", "12"): 5.11},
    "hours": {"today": [1.0, 2.6, 3.9], "usual": [1.0] * 24},
}


class TestTodayBillPanel(unittest.TestCase):
    def test_today(self):
        c = today_chip(SNAP, now=datetime.datetime(2026, 12, 14, 3, 30))
        self.assertEqual((c["value"], c["unit"]), ("$5.06", "so far"))
        self.assertEqual(c["rows"][0], {"label": "Used so far", "value": "7.5 kWh"})
        self.assertEqual(c["rows"][1], {"label": "A usual day by now", "value": "3.5 kWh"})
        self.assertEqual(c["rows"][2], {"label": "Dishwasher", "value": "$1.32"})
        self.assertEqual(chip_content("stat", STATUS_OK, c)["value"], "$5.06 so far")
        self.assertEqual(today_chip({})["value"], "--")

    def test_bill(self):
        c = bill_chip(SNAP, today=datetime.date(2026, 12, 14))
        self.assertEqual((c["caption"], c["percent"]), ("$118 of ~$260", 45))
        self.assertEqual([r["label"] for r in c["rows"]][:4],
                         ["So far", "On track for", "Day 14 of 31", "Dishwasher"])
        self.assertEqual(bill_chip({"ok": True, "cost": {}})["caption"], "--")

    def test_panel(self):
        p = panel_content(STATUS_OK, panel_chip(SNAP))
        self.assertEqual((p["hero"], p["hero_unit"], p["title"]), ("1.35", "kW", "$5.06 today"))
        self.assertEqual(p["subtitle"], "bill on track for ~$260")
        self.assertEqual([r["label"] for r in p["rows"]], ["Kitchen", "Not on a circuit", "Dishwasher"])
        self.assertEqual(p["rows"][0]["lead"][0], "59%")
        self.assertEqual(p["rows"][2]["sub"], "most today")
        self.assertEqual(panel_chip({})["title"], "Connecting to Emporia...")
        big = panel_content(STATUS_OK, panel_chip(dict(SNAP, home_watts=12345)))
        self.assertEqual(big["hero"], "12.3")


if __name__ == "__main__":
    unittest.main()
