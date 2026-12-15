"""venv/bin/python -m unittest services.timers.test_timer"""
import time
import unittest

from services.timers.timer import Timer


def wait_done(t, limit=3.0):
    end = time.time() + limit
    while t.is_running and time.time() < end:
        time.sleep(0.02)


class TestTimer(unittest.TestCase):
    def test_finishes_and_notifies_once(self):
        calls = []
        t = Timer(0.3, "Eggs")
        t.add_listener(calls.append)
        t.start()
        wait_done(t)
        self.assertTrue(t.finished)
        self.assertFalse(t.cancelled)
        self.assertEqual(len(calls), 1)
        self.assertEqual(t.remaining(), 0)

    def test_pause_freezes_and_resume_continues(self):
        t = Timer(10, "Pasta")
        t.start()
        t.pause()
        left = t.remaining()
        time.sleep(0.25)
        self.assertAlmostEqual(t.remaining(), left, places=3)
        t.resume()
        time.sleep(0.2)
        self.assertLess(t.remaining(), left - 0.1)
        t.cancel()

    def test_add_time(self):
        t = Timer(10, "Pasta")
        t.start()
        t.add_time(60)
        self.assertEqual(t.duration, 70)
        self.assertGreater(t.remaining(), 69)
        t.pause()
        t.add_time(60)
        self.assertGreater(t.remaining(), 129)
        t.cancel()

    def test_cancel_skips_on_complete(self):
        t = Timer(10, "Pasta", on_complete={"type": "nope"})
        fired = []
        t.generate_event = lambda j: fired.append(j)
        t.start()
        t.cancel()
        self.assertTrue(t.cancelled)
        self.assertEqual(fired, [])

    def test_round_trip(self):
        t = Timer(600, "Dryer", remaining=300)
        d = t.to_dict()
        r = Timer.from_dict(d)
        self.assertEqual(r.duration, 600)
        self.assertAlmostEqual(r.remaining(), 300, delta=1)
        t.paused = True
        t.paused_left = 120
        r = Timer.from_dict(t.to_dict(), now=time.time() + 9999)
        self.assertTrue(r.paused)
        self.assertAlmostEqual(r.remaining(), 120, delta=0.01)

    def test_old_save_format(self):
        now = time.time()
        r = Timer.from_dict({"label": "Old", "duration": 100, "start_time": now - 40, "on_complete": None}, now=now)
        self.assertAlmostEqual(r.remaining(), 60, delta=1)
        self.assertIsNone(Timer.from_dict({"label": "Old", "duration": 10, "start_time": now - 40}, now=now))


class AlertTest(unittest.TestCase):
    def test_alert_round_trips(self):
        t = Timer(60, "Lamp", {"type": "toast"}, alert=True)
        self.assertTrue(Timer.from_dict(t.to_dict()).alert)
        self.assertFalse(Timer.from_dict(Timer(60, "x").to_dict()).alert)

    def test_bad_event_is_not_ok(self):
        t = Timer(60, "Lamp", {"type": "no_such_event_type"})
        t.process_on_complete()
        self.assertFalse(t.event_ok)



class TestTimerId(unittest.TestCase):
    def test_id_survives_a_save(self):
        t = Timer(100, "Laundry", id=" laundry ")
        self.assertEqual(t.id, "laundry")
        r = Timer.from_dict(t.to_dict())
        self.assertEqual(r.id, "laundry")
        self.assertIsNone(Timer(5, "Eggs").id)
        self.assertIsNone(Timer(5, "Eggs", id="").id)

    def test_restart_updates_in_place(self):
        calls = []
        t = Timer(100, "Laundry", id="laundry")
        t.start()
        t.pause()
        t.restart(0.3, "Dryer", alert=True)
        self.assertFalse(t.paused)
        self.assertEqual((t.label, t.duration, t.alert), ("Dryer", 0.3, True))
        self.assertLess(t.remaining(), 0.31)
        t.add_listener(calls.append)
        end = time.time() + 3
        while not calls and time.time() < end:
            time.sleep(0.02)
        self.assertTrue(t.finished)
        self.assertEqual(len(calls), 1)

    def test_no_event_no_report(self):
        t = Timer(0.2, "Eggs")
        t.start()
        wait_done(t)
        self.assertIsNone(t.event_ok)

if __name__ == "__main__":
    unittest.main()
