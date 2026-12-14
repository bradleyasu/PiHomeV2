"""Headless tests for the Bambu home widget mapping.

Run:  venv/bin/python -m unittest screens.BambuLab.tests.test_widget
"""

import unittest

from screens.BambuLab.bambustate import new_snapshot
from screens.BambuLab.widgets.print_widget import (
    filament_chip, finish_chip, layers_chip, panel_chip, print_chip, print_window)
from util.homewidgets import STATUS_OK, chip_content, panel_content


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


SPOOLS = [
    {"slot": 1, "name": "Support for PLA", "color": (1, 1, 1, 1), "remain": -1, "temps": "190-230\u00b0"},
    {"slot": 2, "name": "PLA Matte", "color": (1, 1, 1, 1), "remain": -1, "temps": "190-230\u00b0"},
    {"slot": 3, "name": "PLA Matte", "color": (0, 0, 0, 1), "remain": -1, "temps": "190-230\u00b0"},
    {"slot": 4, "name": "PETG Translucent", "color": (0.557, 0.557, 0.557, 1), "remain": -1,
     "temps": "230-260\u00b0"},
]
NOW = 1_800_000_000


class TestHomeCards(unittest.TestCase):
    def running(self, **kw):
        base = dict(gcode_state="RUNNING", progress=46, eta_minutes=72, layer_current=142,
                    layer_total=310, job_name="Planter base", spools=SPOOLS, active_slot=1,
                    nozzle=220, nozzle_target=220, bed=64, bed_target=65, ams_humidity=42)
        base.update(kw)
        return snap(**base)

    def test_window_from_start_or_estimate(self):
        self.assertEqual(print_window(self.running(), NOW - 62 * 60, NOW), (62, 134))
        self.assertEqual(print_window(self.running(progress=50, eta_minutes=60), None, NOW), (60, 120))
        self.assertIsNone(print_window(self.running(progress=0), None, NOW))

    def test_panel_printing(self):
        p = panel_content(STATUS_OK, panel_chip(self.running(), [], "X1-Carbon", NOW - 3600, NOW))
        self.assertEqual((p["key"], p["hero"], p["hero_unit"], p["badge"]),
                         ("X1-CARBON", "46%", "", ("Printing", "good")))
        self.assertTrue(p["subtitle"].startswith("1h 12m left, done "))
        self.assertEqual(p["track"]["left"], "Layer 142 of 310")
        self.assertEqual([r["label"] for r in p["rows"]], ["PLA Matte", "Nozzle", "Bed"])
        self.assertEqual(p["rows"][0]["lead"], ("2", (1.0, 1.0, 1.0, 1.0)))
        self.assertEqual((p["rows"][2]["value"], p["rows"][2]["sub"]), ("64C", "of 65C"))

    def test_panel_paused_and_fault(self):
        p = panel_chip(self.running(gcode_state="PAUSE"), [], "", None, NOW)
        self.assertEqual((p["key"], p["badge"]["text"]), ("PRINTER", "Paused"))
        p = panel_chip(self.running(alert_active=True, alert_text="Nozzle clog. Check it."), [], "")
        self.assertEqual((p["title"], p["subtitle"], p["tone"]), ("Nozzle clog", "Check it.", "warn"))
        self.assertEqual(p["rows"][0]["value"], "46%")

    def test_panel_idle(self):
        idle = snap(gcode_state="FINISH", spools=SPOOLS, ams_humidity=42)
        last = {"name": "Planter base", "ok": True, "ended": NOW - 2 * 3600, "minutes": 221}
        p = panel_content(STATUS_OK, panel_chip(idle, [last], "X1-Carbon", None, NOW))
        self.assertEqual((p["key"], p["title"], p["subtitle"]),
                         ("X1-CARBON - LAST PRINT", "Planter base", "Finished 2 hours ago in 3h 41m"))
        self.assertEqual([r["label"] for r in p["rows"]],
                         ["Support for PLA", "PLA Matte", "2 more spools"])
        self.assertEqual(p["rows"][0]["value"], "190-230C")
        self.assertEqual((p["rows"][2]["value"], p["rows"][2]["sub"]), ("42%", "humidity"))
        p = panel_chip(idle, [], "X1-Carbon", None, NOW)
        self.assertEqual((p["title"], p["subtitle"]), ("Ready to print", "AMS at 42% humidity"))
        failed = dict(last, ok=False, progress=30)
        self.assertEqual(panel_chip(idle, [failed], "", None, NOW)["subtitle"],
                         "Failed at 30%, 2 hours ago")

    def test_panel_offline(self):
        p = panel_content(STATUS_OK, panel_chip(new_snapshot(), [], "X1-Carbon"))
        self.assertEqual((p["title"], p["hidden"]), ("Printer offline", True))
        p = panel_content(STATUS_OK, panel_chip(self.running(), [], "X1-Carbon"))
        self.assertFalse(p["hidden"])

    def test_finish_timeline(self):
        c = finish_chip(self.running(), NOW - 62 * 60, NOW)
        self.assertTrue(c["key"].startswith("PRINT - DONE "))
        self.assertEqual((c["range"], c["shade"], c["value"]), ([0, 134], 62, "1h 12m left"))
        content = chip_content("timeline", STATUS_OK, c)
        self.assertEqual([m[1] for m in content["graphic"]["marks"]][1], "46%")
        self.assertEqual(content["aside"], "Planter base")
        c = finish_chip(self.running(gcode_state="PAUSE"), NOW - 62 * 60, NOW)
        self.assertEqual((c["key"], c["tone"]), ("PAUSED - 46% DONE", "warn"))

    def test_finish_when_not_printing(self):
        c = finish_chip(snap(gcode_state="FINISH", progress=100))
        self.assertEqual((c["value"], c["tone"]), ("Print complete", "good"))
        self.assertNotIn("marks", c)
        self.assertEqual(chip_content("timeline", STATUS_OK, c)["value"], "Print complete")

    def test_filament(self):
        c = chip_content("stat", STATUS_OK, filament_chip(self.running()))
        self.assertEqual((c["key"], c["value"], c["lead"]),
                         ("FILAMENT", "PLA Matte", ("2", (1.0, 1.0, 1.0, 1.0))))
        self.assertEqual(len(c["rows"]), 5)
        self.assertEqual((c["rows"][3]["label"], c["rows"][3]["value"]), ("PETG Translucent", "230-260C"))
        self.assertEqual(c["rows"][4], {"lead": None, "label": "AMS humidity", "value": "42%"})
        idle = filament_chip(snap(spools=SPOOLS, ams_humidity=65))
        self.assertEqual((idle["value"], idle["key"], idle["tone"]),
                         ("4 spools loaded", "FILAMENT - DAMP", "warn"))
        self.assertEqual(filament_chip(snap())["value"], "No spools")
        self.assertEqual(filament_chip(new_snapshot())["value"], "Printer offline")


if __name__ == "__main__":
    unittest.main()
