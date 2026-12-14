"""Headless tests for the Bambu home widget mapping.

Run:  venv/bin/python -m unittest screens.BambuLab.tests.test_widget
"""

import unittest

from screens.BambuLab.bambustate import new_snapshot
from screens.BambuLab.widgets.print_widget import layers_chip, print_chip
from util.homewidgets import STATUS_OK, chip_content


def snap(**kw):
    s = new_snapshot()
    s.update(connected=True, connection_state="connected")
    s.update(kw)
    return s


class TestPrintChip(unittest.TestCase):
    def test_offline(self):
        c = print_chip(new_snapshot())
        self.assertEqual((c["caption"], c["tone"]), ("Printer offline", "default"))

    def test_running_with_eta(self):
        c = print_chip(snap(gcode_state="RUNNING", progress=72, eta_minutes=38))
        self.assertEqual((c["key"], c["percent"], c["caption"]), ("PRINTING", 72, "38 min left"))
        c = print_chip(snap(gcode_state="RUNNING", progress=10, eta_minutes=125))
        self.assertEqual((c["caption"], c["style"]), ("2h 5m left", "ring"))
        c = print_chip(snap(gcode_state="RUNNING", progress=10, eta_minutes=0))
        self.assertEqual(c["caption"], "Printing")

    def test_states(self):
        self.assertEqual(print_chip(snap(gcode_state="PAUSE", progress=45))["caption"], "Paused")
        done = print_chip(snap(gcode_state="FINISH", progress=99))
        self.assertEqual((done["percent"], done["tone"]), (100, "good"))
        self.assertEqual(print_chip(snap(gcode_state="FAILED"))["tone"], "danger")
        self.assertEqual(print_chip(snap(gcode_state="SLICING"))["caption"], "Preparing")
        self.assertEqual(print_chip(snap(gcode_state="IDLE"))["caption"], "Idle")

    def test_alert_wins(self):
        c = print_chip(snap(gcode_state="RUNNING", progress=50, alert_active=True, alert_text="Filament runout"))
        self.assertEqual((c["caption"], c["tone"]), ("Filament runout", "danger"))

    def test_bad_progress(self):
        self.assertEqual(print_chip(snap(gcode_state="RUNNING", progress="x"))["percent"], 0)

    def test_renders_through_template(self):
        c = chip_content("progress", STATUS_OK, print_chip(snap(gcode_state="RUNNING", progress=72, eta_minutes=38)))
        self.assertEqual((c["key"], c["value"], c["progress"], c["ring"]),
                         ("PRINTING", "38 min left", None, (0.72, "72")))


class TestLayersChip(unittest.TestCase):
    def test_running(self):
        c = layers_chip(snap(gcode_state="RUNNING", progress=64, eta_minutes=72, layer_current=148, layer_total=240))
        self.assertEqual((c["key"], c["value"], c["total"], c["done"], c["active"]),
                         ("LAYER 148 / 240", "1h 12m left", 10, 6, True))

    def test_paused_and_idle(self):
        c = layers_chip(snap(gcode_state="PAUSE", progress=45))
        self.assertEqual((c["key"], c["value"], c["done"], c["active"]), ("PRINTER", "Paused", 4, False))
        c = layers_chip(snap(gcode_state="IDLE"))
        self.assertEqual((c["value"], "total" in c), ("Idle", False))


if __name__ == "__main__":
    unittest.main()
