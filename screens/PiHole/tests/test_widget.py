"""Headless tests for the Pi-hole home widget mapping.

Run:  venv/bin/python -m unittest screens.PiHole.tests.test_widget
"""

import unittest

from screens.PiHole.widgets.blocked_widget import blocked_chip
from util.homewidgets import STATUS_OK, chip_content


class TestBlockedChip(unittest.TestCase):
    def test_v6_summary(self):
        c = blocked_chip({"queries": {"blocked": 4218, "percent_blocked": 12.4}}, "enabled")
        self.assertEqual((c["value"], c["unit"], c["tone"]), ("4,218", "blocked (12%)", "accent"))

    def test_v5_summary(self):
        c = blocked_chip({"ads_blocked_today": "77", "ads_percentage_today": "3.1"}, None)
        self.assertEqual((c["value"], c["unit"]), ("77", "blocked (3%)"))

    def test_blocking_disabled(self):
        c = blocked_chip({"queries": {"blocked": 10}}, "disabled")
        self.assertEqual((c["value"], c["tone"]), ("Off", "warn"))

    def test_missing_fields(self):
        self.assertEqual(blocked_chip({}, None)["value"], "--")
        self.assertEqual(blocked_chip({"queries": {"blocked": 5}}, None)["unit"], "blocked today")

    def test_renders_through_template(self):
        c = chip_content("stat", STATUS_OK, blocked_chip({"queries": {"blocked": 1200}}, "enabled"))
        self.assertEqual(c["value"], "1,200 blocked today")


if __name__ == "__main__":
    unittest.main()
