"""Headless tests for the Emporia home widget mapping.

Run:  venv/bin/python -m unittest screens.EmporiumPower.tests.test_widget
"""

import unittest

from screens.EmporiumPower.widgets.power_widget import power_chip, spark_points
from util.homewidgets import STATUS_OK, chip_content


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


if __name__ == "__main__":
    unittest.main()
