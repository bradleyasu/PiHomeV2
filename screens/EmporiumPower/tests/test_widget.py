"""Headless tests for the Emporia home widget mapping.

Run:  venv/bin/python -m unittest screens.EmporiumPower.tests.test_widget
"""

import unittest

from screens.EmporiumPower.widgets.power_widget import power_chip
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


if __name__ == "__main__":
    unittest.main()
