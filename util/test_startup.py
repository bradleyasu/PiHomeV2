"""Startup tracker, crash guard and what's new. Run:
venv/bin/python -m unittest util.test_startup"""

import os
import tempfile
import time
import unittest

from util import startup as su


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.s = su.Startup(clock=self.clock)
        self.seen = []
        self.s.add_listener(self.seen.append)

    def finish_all(self, except_key=None):
        for key, _ in su.STEPS:
            if key != except_key:
                self.s.done(key, "ok")

    def test_ready_waits_for_every_step_and_a_moment(self):
        self.finish_all()
        self.assertFalse(self.s.ready())               # shown less than MIN_SHOW_S
        self.clock.t += su.MIN_SHOW_S
        self.assertTrue(self.s.ready())
        self.assertEqual(self.s.ready_in(), 1)

    def test_timings_count_from_the_card(self):
        self.clock.t += 30                         # a slow Pi: Home appears 30 s in
        self.finish_all(except_key="weather")
        self.s.shown()
        self.assertFalse(self.s.ready())           # the card gets its own time
        self.clock.t += su.CEILING_S - 1
        self.assertFalse(self.s.ready())
        self.clock.t += 1
        self.assertTrue(self.s.ready())

    def test_never_ready_while_apps_load(self):
        self.s.shown()
        self.s.running("apps", "3 of 30")
        self.clock.t += 60
        self.assertFalse(self.s.ready())
        self.s.done("apps", "30 loaded")
        self.assertFalse(self.s.ready())           # the ceiling starts now
        self.clock.t += su.CEILING_S
        self.assertTrue(self.s.ready())

    def test_ceiling(self):
        self.finish_all(except_key="weather")
        self.s.running("weather")
        self.clock.t += 10
        self.assertFalse(self.s.ready())
        self.clock.t += su.CEILING_S
        self.assertTrue(self.s.ready())

    def test_failures_count_as_finished_and_listeners_hear_changes_once(self):
        self.finish_all(except_key="homeassistant")
        self.s.failed("homeassistant", "Didn't answer")
        self.s.failed("homeassistant", "Didn't answer")
        self.assertEqual([f["key"] for f in self.s.failures()], ["homeassistant"])
        self.assertTrue(self.s.all_finished())
        self.assertEqual(self.seen.count("homeassistant"), 1)
        self.s.done("homeassistant", "Connected")
        self.assertEqual(self.s.failures(), [])

    def test_retry_runs_on_a_thread(self):
        hit = []
        self.s.failed("network", "No network", retry=lambda: hit.append(1))
        self.assertTrue(self.s.retry("network"))
        for _ in range(50):
            if hit:
                break
            time.sleep(0.01)
        self.assertEqual(hit, [1])
        self.assertEqual(self.s.state("network"), su.RUNNING)
        self.assertFalse(self.s.retry("apps"))

    def test_progress_and_left(self):
        self.assertEqual(self.s.progress(), 0)
        self.s.done("network"); self.s.running("apps")
        self.assertAlmostEqual(self.s.progress(), 1.5 / 6)
        self.assertTrue(self.s.left_text().startswith("About "))
        for key in ("apps", "services", "widgets"):
            self.s.done(key)
        self.s.running("homeassistant")
        self.assertEqual(self.s.left_text(), "Waiting for Home Assistant and Weather")

    def test_apps_value(self):
        self.assertEqual(su.apps_value(34, []), "34 loaded")
        self.assertEqual(su.apps_value(33, ["Hex"]), "33 loaded, Hex didn't")
        self.assertEqual(su.apps_value(32, ["Hex", "Bus"]), "32 loaded, 2 didn't")
        self.assertEqual(su.last_line("Traceback...\n  File x\nKeyError: 'a'\n"), "KeyError: 'a'")


class GuardTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.path = os.path.join(d, "c", "guard.json")
        self.flag = os.path.join(d, "c", "safe_next")

    def test_clean_run_then_crash_then_streak(self):
        g = su.CrashGuard(self.path, safe_next=self.flag).begin("abc")
        self.assertFalse(g.crashed)
        g.healthy()
        self.assertFalse(os.path.exists(self.path))
        # A start that dies with an error...
        g = su.CrashGuard(self.path, clock=lambda: 1000.0, safe_next=self.flag).begin("abc")
        g.note_step("loading apps")
        g.record_error("Traceback\nValueError: boom")
        g2 = su.CrashGuard(self.path, safe_next=self.flag).begin("abc")
        self.assertEqual((g2.crashed, g2.streak, g2.step, g2.safe), (True, 1, "loading apps", False))
        self.assertIn("boom", g2.error)
        # ...and dies again without one.
        g3 = su.CrashGuard(self.path, safe_next=self.flag).begin("abc")
        self.assertEqual((g3.streak, g3.error, g3.safe, g3.asked_safe), (2, "", True, False))
        text = su.crash_summary(g3)
        self.assertTrue(text.startswith("Twice in a row, at "))
        self.assertIn("No error was caught", text)
        g3.clean_exit()
        self.assertFalse(su.CrashGuard(self.path, safe_next=self.flag).begin().crashed)

    def test_restart_in_safe_start_once(self):
        g = su.CrashGuard(self.path, safe_next=self.flag).begin()
        g.ask_safe_next()
        g.clean_exit()
        g2 = su.CrashGuard(self.path, safe_next=self.flag).begin()
        self.assertEqual((g2.crashed, g2.safe, g2.asked_safe), (False, True, True))
        g2.clean_exit()
        self.assertFalse(su.CrashGuard(self.path, safe_next=self.flag).begin().safe)

    def test_summary_without_details(self):
        g = su.CrashGuard(self.path)
        g.crashed, g.streak, g.error = True, 1, "x"
        self.assertEqual(su.crash_summary(g), "During the last start.")


class NewsTest(unittest.TestCase):
    def test_items(self):
        items, more = su.news_items([
            "Hex: redesign, PiHome opponent", "deploy web v1.11.0", "Merge branch x",
            "Wallpaper: shuffle My Uploads instead of going in order", "Fix a typo",
            "A: b", "C: d"], limit=4)
        self.assertEqual(items[0], ("Hex", "Redesign, PiHome opponent"))
        self.assertEqual(items[2], ("Fix a typo", ""))
        self.assertEqual(more, 1)

    def test_whats_new_remembers_the_version(self):
        path = os.path.join(tempfile.mkdtemp(), "v.json")
        log = lambda old, new: ["Hex: new look"] if (old, new) == ("aaa", "bbb") else []
        self.assertIsNone(su.whats_new(path, "aaa", log))        # first time: nothing to compare
        self.assertIsNone(su.whats_new(path, "aaa", log))        # same version
        news = su.whats_new(path, "bbb", log)
        self.assertEqual((news["from"], news["to"], news["items"]), ("aaa", "bbb", [("Hex", "New look")]))
        self.assertIsNone(su.whats_new(path, "bbb", log))
        self.assertIsNone(su.whats_new(path, "", log))


if __name__ == "__main__":
    unittest.main()
