"""Headless tests for the redesign's parsing and view model.

Run: venv/bin/python -m unittest screens.BambuLab.tests.test_view
"""

import datetime
import unittest

from screens.BambuLab import bambuview as bv
from screens.BambuLab.bambustate import new_snapshot, parse_print

# Trimmed from a real X1-Carbon report (firmware 01.12, one AMS, idle).
REPORT = {
    "gcode_state": "IDLE", "stg_cur": -1, "spd_lvl": 2, "spd_mag": 100,
    "nozzle_temper": 21.0, "bed_temper": 20.0, "nozzle_diameter": "0.4",
    "nozzle_type": "HX01", "wifi_signal": "-57dBm",
    "cooling_fan_speed": "15", "big_fan1_speed": "6", "big_fan2_speed": "0",
    "lights_report": [{"mode": "on", "node": "chamber_light"},
                      {"mode": "flashing", "node": "work_light"}],
    "ipcam": {"timelapse": "disable", "resolution": "720p"},
    "xcam": {"spaghetti_detector": True, "first_layer_inspector": True,
             "halt_print_sensitivity": "medium"},
    "device": {"ctc": {"info": {"temp": 22}}},
    "hms": [], "print_error": 0,
    "ams": {
        "tray_now": "1",
        "ams": [{"id": "0", "humidity": "2", "humidity_raw": "42", "temp": "23.1", "tray": [
            {"id": "0", "tray_type": "PLA-S", "tray_sub_brands": "Support for PLA",
             "tray_color": "FFFFFFFF", "remain": 0, "nozzle_temp_min": "190",
             "nozzle_temp_max": "230"},
            {"id": "1", "tray_type": "PLA", "tray_sub_brands": "PLA Matte",
             "tray_color": "FFFFFFFF", "remain": 0, "nozzle_temp_min": "190",
             "nozzle_temp_max": "230"},
            {"id": "2", "tray_type": "PLA", "tray_sub_brands": "PLA Matte",
             "tray_color": "000000FF", "remain": 0, "nozzle_temp_min": "190",
             "nozzle_temp_max": "230"},
            {"id": "3", "tray_type": "PETG", "tray_sub_brands": "PETG Translucent",
             "tray_color": "8E8E8E80", "remain": 0, "nozzle_temp_min": "230",
             "nozzle_temp_max": "260"},
        ]}],
    },
}


def snap(**extra):
    s = parse_print(REPORT, new_snapshot())
    s["connected"] = True
    s.update(extra)
    return s


class ParseTests(unittest.TestCase):
    def test_extras(self):
        s = snap()
        self.assertTrue(s["light_on"])
        self.assertEqual(s["fans"], {"part": 100, "aux": 40, "chamber": 0})
        self.assertEqual(s["speed_level"], 2)
        self.assertFalse(s["timelapse"])
        self.assertTrue(s["xcam"]["spaghetti_detector"])
        self.assertNotIn("halt_print_sensitivity", s["xcam"])
        self.assertEqual(s["nozzle_info"], "0.4 mm hardened steel")
        self.assertEqual(s["chamber"], 22.0)

    def test_spools(self):
        s = snap()
        self.assertEqual(len(s["spools"]), 4)
        self.assertEqual(s["active_slot"], 1)
        self.assertEqual(s["ams_humidity"], 42)
        self.assertAlmostEqual(s["ams_temp"], 23.1)
        first = s["spools"][0]
        self.assertEqual((first["slot"], first["name"], first["temps"]),
                         (1, "Support for PLA", "190-230°"))
        # Every spool reports 0: the printer isn't estimating, so "unknown".
        self.assertTrue(all(sp["remain"] == -1 for sp in s["spools"]))

    def test_remain_kept_when_tracked(self):
        report = dict(REPORT)
        ams = {"tray_now": "255", "ams": [{"id": "0", "tray": [
            {"id": "0", "tray_type": "PLA", "tray_color": "FF0000FF", "remain": 72},
            {"id": "1", "tray_type": ""}]}]}
        report["ams"] = ams
        s = parse_print(report, new_snapshot())
        self.assertEqual(s["spools"][0]["remain"], 72)
        self.assertIsNone(s["active_slot"])
        self.assertEqual(bv.spool_short(s["spools"][1]), "Empty")
        self.assertEqual(bv.spool_caption(s["spools"][1]), "Slot 2 - empty")

    def test_delta_keeps_extras(self):
        s = parse_print({"mc_percent": 5}, snap())
        self.assertEqual(len(s["spools"]), 4)
        self.assertTrue(s["light_on"])


class ModeTests(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(bv.mode(snap(), configured=False), bv.MODE_SETUP)
        self.assertEqual(bv.mode(snap(connected=False)), bv.MODE_OFFLINE)
        self.assertEqual(bv.mode(snap()), bv.MODE_IDLE)
        self.assertEqual(bv.mode(snap(gcode_state="RUNNING")), bv.MODE_PRINTING)
        self.assertEqual(bv.mode(snap(gcode_state="PAUSE")), bv.MODE_PRINTING)
        self.assertEqual(bv.mode(snap(gcode_state="PAUSE", alert_active=True)), bv.MODE_FAULT)
        self.assertEqual(bv.mode(snap(gcode_state="FINISH")), bv.MODE_IDLE)

    def test_pill(self):
        self.assertEqual(bv.pill(snap(), bv.MODE_IDLE), ("Ready", "muted"))
        self.assertEqual(bv.pill(snap(gcode_state="RUNNING"), bv.MODE_PRINTING),
                         ("Printing", "good"))
        self.assertEqual(bv.pill(snap(gcode_state="PAUSE", alert_active=True), bv.MODE_FAULT),
                         ("Paused - needs you", "warn"))
        self.assertEqual(bv.pill(snap(connected=False, connection_state="error"),
                                 bv.MODE_OFFLINE), ("Offline", "danger"))


class TextTests(unittest.TestCase):
    def test_duration_and_clock(self):
        self.assertEqual(bv.duration(72), "1h 12m")
        self.assertEqual(bv.duration(45), "45m")
        self.assertEqual(bv.duration(120), "2h")
        self.assertEqual(bv.duration(0), "-")
        now = datetime.datetime(2026, 12, 14, 14, 30)
        self.assertEqual(bv.done_at(72, now), "3:42 PM")
        self.assertEqual(bv.done_at(600, now), "12:30 AM")

    def test_job_line(self):
        s = snap(gcode_state="RUNNING", stage=0, layer_current=142, layer_total=310)
        self.assertEqual(bv.job_line(s), "Layer 142 of 310 - Standard speed")
        self.assertEqual(bv.job_line(snap(gcode_state="PREPARE", stage=14)),
                         "Cleaning the nozzle")
        self.assertEqual(bv.layer_segments(s), (5, True))
        self.assertEqual(bv.layer_text(s), "142 of 310")

    def test_temps(self):
        self.assertEqual(bv.temp_row(219.6, 220), ("220°", " /220"))
        self.assertEqual(bv.temp_row(38, 0), ("38°", ""))
        self.assertEqual(bv.temp_fill(110, 220, 300), 0.5)
        self.assertEqual(bv.temp_fill(30, 0, 60), 0.5)

    def test_spool_text(self):
        s = snap()
        self.assertEqual(bv.humidity_text(s), "42% humidity - 23°C")
        self.assertEqual(bv.spool_caption(s["spools"][2]), "Slot 3 - black")
        self.assertEqual(bv.spool_short(s["spools"][0]), "Support")
        self.assertEqual(bv.spool_short(s["spools"][3]), "PETG")
        self.assertEqual(bv.spool_right(s["spools"][3]), "230-260°")

    def test_fault_lines(self):
        s = snap(alert_text="AMS A Slot 2 filament has run out. Please insert a new "
                            "filament.", alert_code="0700_2000_0002_0001", alert_more="+1")
        self.assertEqual(bv.fault_lines(s), ("AMS A Slot 2 filament has run out",
                                             "Please insert a new filament."))
        self.assertEqual(bv.fault_meta(s), "Code 0700_2000_0002_0001 - +1 more")
        self.assertEqual(bv.fault_lines(snap(alert_text="Door open")), ("Door open", ""))


class FactTests(unittest.TestCase):
    def test_facts(self):
        self.assertEqual(bv.printer_facts(snap()), [
            ("Nozzle", "0.4 mm hardened steel"), ("Wi-Fi", "Strong (-57 dBm)"),
            ("Spaghetti check", "On"), ("Timelapse", "Off")])
        self.assertEqual(bv.wifi_text("-75dBm"), "Weak (-75 dBm)")
        self.assertEqual(bv.wifi_text(""), "")


class HistoryTests(unittest.TestCase):
    def test_entry_on_finish(self):
        prev = snap(gcode_state="RUNNING", job_name="Knob", progress=99)
        done = snap(gcode_state="FINISH", job_name="Knob", progress=100)
        entry = bv.history_entry(prev, done, started_at=1000, now=1000 + 22 * 60)
        self.assertEqual(entry, {"name": "Knob", "ok": True, "ended": 2320,
                                 "minutes": 22, "progress": 100})
        self.assertEqual(bv.history_meta(entry), "22m")
        self.assertIsNone(bv.history_entry(done, done, 1000))

    def test_failed_and_baseline(self):
        prev = snap(gcode_state="RUNNING", progress=31)
        failed = snap(gcode_state="FAILED", progress=31)
        entry = bv.history_entry(prev, failed, None, now=5000)
        self.assertFalse(entry["ok"])
        self.assertEqual(bv.history_meta(entry), "Failed at 31%")
        unseeded = dict(prev, seeded=False)
        self.assertIsNone(bv.history_entry(unseeded, failed, None))

    def test_add_history_limit(self):
        hist = []
        for i in range(25):
            hist = bv.add_history(hist, {"name": str(i)})
        self.assertEqual(len(hist), bv.HISTORY_LIMIT)
        self.assertEqual(hist[0]["name"], "24")

    def test_ago(self):
        self.assertEqual(bv.ago(1000, now=1030), "just now")
        self.assertEqual(bv.ago(0, now=1030), "")
        self.assertEqual(bv.ago(1000, now=1000 + 7200), "2 hours ago")
        self.assertEqual(bv.ago(1000, now=1000 + 86400 * 1.5), "yesterday")


class CommandTests(unittest.TestCase):
    def test_commands(self):
        self.assertEqual(bv.command("light", False, seq="7")["system"]["led_mode"], "off")
        self.assertEqual(bv.command("pause")["print"]["command"], "pause")
        self.assertEqual(bv.command("speed", 3)["print"],
                         {"sequence_id": "0", "command": "print_speed", "param": "3"})
        self.assertIsNone(bv.command("speed", 9))
        self.assertEqual(bv.command("fan", ("aux", 50))["print"]["param"], "M106 P2 S128\n")
        self.assertIsNone(bv.command("fan", ("nope", 50)))
        x = bv.command("xcam", ("spaghetti_detector", False))["xcam"]
        self.assertEqual((x["module_name"], x["enable"]), ("spaghetti_detector", False))
        self.assertIsNone(bv.command("explode"))


if __name__ == "__main__":
    unittest.main()
