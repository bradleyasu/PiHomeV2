"""Headless tests for the Dev Tools view model: python3 screens/DevTools/tests/test_view.py"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))

from screens.DevTools import dtview as v  # noqa: E402

LOG = """2026-12-16 08:53:01,100 : [ INFO ] : ---------------PIHOME LOGGER STARTED---------------
2026-12-16 08:55:51,502 : [ ERROR ] : BambuLab service: MQTT error: [Errno 113] No route to host
2026-12-16 08:56:38,442 : [ WARNING ] : Request Status: 200
2026-12-16 08:56:54,639 : [ ERROR ] : BambuLab service: MQTT error: [Errno 113] No route to host
2026-12-16 08:57:10,000 : [ ERROR ] : Calendar fetch failed after 3 s
Traceback (most recent call last):
  File "x.py", line 1
2026-12-16 08:57:30,000 : [ ERROR ] : Calendar fetch failed after 4 s
2026-12-16 08:57:57,838 : [ ERROR ] : BambuLab service: MQTT error: [Errno 113] No route to host
"""


class ViewTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(v.parse_temp("64.5"), 64.5)
        self.assertEqual(v.parse_temp("temp=48.3'C"), 48.3)
        self.assertIsNone(v.parse_temp("N/A"))
        self.assertEqual(v.parse_throttled("throttled=0x20000"), 0x20000)
        self.assertIsNone(v.parse_throttled(""))

    def test_health(self):
        self.assertEqual(v.health(45, 0)[:3], ("Running well", "good", "Cool"))
        text, tone, title, note = v.health(64.5, 0x20000)
        self.assertEqual((text, tone, title), ("Running warm", "warn", "Warm, but fine"))
        self.assertIn("since boot", note)
        self.assertEqual(v.health(50, 0x4)[1], "danger")
        self.assertEqual(v.health(50, 0x1)[0], "Low power")
        self.assertEqual(v.health(None, None)[2], "No temperature here")

    def test_duration(self):
        self.assertEqual(v.duration(163500), "1d 21h")
        self.assertEqual(v.duration(3 * 3600 + 300), "3h 5m")
        self.assertEqual(v.duration(200), "3 min")

    def test_vitals(self):
        rows = v.vitals({"used_mb": 442, "total_mb": 906}, {"used_gb": 6.4, "total_gb": 29.0},
                        0.2, 4, 163500, 200)
        self.assertEqual(rows[0][2:4], ("442 MB", "of 906 MB"))
        self.assertEqual(rows[1][2:4], ("6.4 GB", "of 29 GB"))
        self.assertEqual(rows[2][2:4], ("5%", "4 cores, quiet"))
        self.assertEqual(rows[3][2:4], ("1d 21h", "PiHome: 3 min"))
        empty = v.vitals({}, {}, None, 0, None, 0)
        self.assertEqual(empty[0][2], "--")

    def test_log(self):
        entries = v.parse_log(LOG)
        self.assertEqual(len(entries), 7)
        self.assertEqual(entries[1]["source"], "BambuLab")
        self.assertEqual(entries[1]["message"], "MQTT error: [Errno 113] No route to host")
        self.assertEqual(entries[2]["source"], "PiHome")
        self.assertIn("Traceback", entries[4]["detail"])
        rows = v.problems(entries)
        self.assertEqual([(r["source"], r["count"]) for r in rows],
                         [("BambuLab", 3), ("PiHome", 2), ("PiHome", 1)])
        self.assertEqual(rows[0]["time"], "08:57")
        self.assertEqual(len(v.problems(entries, show_all=True)), 4)
        self.assertEqual(v.log_summary(entries), "5 errors, 1 warning; repeats folded into 3 rows")
        self.assertEqual(v.log_summary(entries[:1]), "Nothing went wrong since PiHome started")

    def test_misc(self):
        self.assertEqual(v.version_text({"hash": "4f371a3", "ago": "5 minutes ago", "subject": "x"}),
                         ("4f371a3, updated 5 min ago", "x"))
        self.assertEqual(v.version_text({})[0], "Version unknown")
        self.assertEqual(v.level_index("warning"), 2)
        self.assertEqual(v.level_index("bogus"), 1)
        self.assertTrue(v.short_message("x" * 200).endswith("..."))


if __name__ == "__main__":
    unittest.main()
