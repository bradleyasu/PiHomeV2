"""Pure parts of util/updates.py and util/power.py.

    venv/bin/python -m unittest util.test_updates
"""

import unittest

from util import power
from util import updates as up


class UpdatesTest(unittest.TestCase):

    def test_settings(self):
        self.assertEqual(up.read_when("Automatically at night"), "night")
        self.assertEqual(up.read_when("Ask me"), "ask")
        self.assertEqual(up.read_when("Off"), "off")
        self.assertEqual(up.read_when(""), "night")
        self.assertEqual(up.read_channel("Releases"), "releases")
        self.assertEqual(up.read_channel("Latest"), "latest")
        self.assertEqual(up.read_channel(""), "latest")

    def test_pick_release(self):
        self.assertEqual(up.pick_release(["v1.9.0", "v1.10.0", "v1.2"]), "v1.10.0")
        self.assertEqual(up.pick_release(["home-m1", "v2.0.0"]), "v2.0.0")
        self.assertIsNone(up.pick_release(["home-m1", "home-classic"]))

    def test_status(self):
        now = 100000
        self.assertEqual(up.status_text(None, now), "Not checked yet")
        self.assertEqual(up.status_text({"state": up.CURRENT, "checked_at": now - 7200}, now),
                         "Up to date, checked 2 h ago")
        self.assertEqual(up.status_text({"state": up.AVAILABLE, "count": 3, "label": "48c2fc9",
                                         "checked_at": now}, now), "3 changes ready (48c2fc9)")
        self.assertEqual(up.status_text({"state": up.FAILED, "checked_at": now - 30}, now),
                         "Couldn't check, just now")

    def test_night(self):
        info = {"state": up.AVAILABLE, "target": "abc"}
        self.assertTrue(up.night_due("night", info, 3, up.IDLE_S, None))
        self.assertFalse(up.night_due("night", info, 4, up.IDLE_S, None))
        self.assertFalse(up.night_due("night", info, 3, 60, None))        # someone's using it
        self.assertFalse(up.night_due("night", info, 3, up.IDLE_S, "abc"))  # tried tonight
        self.assertFalse(up.night_due("ask", info, 3, up.IDLE_S, None))
        self.assertFalse(up.night_due("night", {"state": up.CURRENT}, 3, up.IDLE_S, None))

    def test_result_notice(self):
        self.assertIsNone(up.result_notice(None))
        self.assertIsNone(up.result_notice({"ok": True}))
        self.assertIsNone(up.result_notice({"rolled_back": True, "seen": True}))
        title, text, _ = up.result_notice({"rolled_back": True, "from": "aaa1111", "to": "bbb2222"})
        self.assertEqual(title, "Update didn't start")
        self.assertIn("went back to aaa1111", text)
        title, text, _ = up.result_notice({"ok": False, "error": "Couldn't download the update"})
        self.assertEqual(text, "Couldn't download the update.")

    def test_unit(self):
        t = up.unit_text("/usr/local/PiHome")
        self.assertIn("ExecStart=/usr/bin/python3 /usr/local/PiHome/util/updaterun.py", t)
        self.assertIn("Type=oneshot", t)


class PowerTest(unittest.TestCase):

    def test_plans(self):
        for action in power.ACTIONS:
            p = power.plan(action)
            self.assertIn("%d", p["title"])
            self.assertTrue(p["rows"])
            for _, label, value in p["rows"]:
                self.assertTrue(label.isascii() and value.isascii())
        self.assertTrue(power.plan("shutdown")["danger"])
        self.assertEqual(power.plan("restart", "apps")["sub"], power.REASONS["apps"])
        self.assertEqual(power.plan("reboot", "Because")["sub"], "Because")

    def test_take_defaults_to_update(self):
        power._pending = None
        self.assertEqual(power.take(), {"action": "update", "reason": "", "ask": False})
        power._pending = {"action": "reboot", "reason": "", "ask": True}
        self.assertEqual(power.take()["action"], "reboot")
        self.assertEqual(power.take()["action"], "update")


if __name__ == "__main__":
    unittest.main()
