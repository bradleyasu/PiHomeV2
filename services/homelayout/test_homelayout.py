"""Headless unit tests for services.homelayout (read path + default fill).

Run:  venv/bin/python -m unittest services.homelayout.test_homelayout
"""

import json
import os
import shutil
import tempfile
import unittest

from datetime import datetime

from services.homelayout.homelayout import (
    DEFAULT_SCHEDULE, HomeLayout, LayoutError, in_window, next_boundary, parse_window,
)
from util.homewidgets import (
    HomeWidgetProvider, HomeWidgetRegistry, WidgetEntry, STATUS_NEEDS_SETUP, STATUS_OK,
)


class P(HomeWidgetProvider):
    def __init__(self, status=STATUS_OK):
        self._status = status

    def status(self):
        return self._status


class TestHomeLayout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "home_layout.json")
        self.reg = HomeWidgetRegistry(scheduler=lambda fn: fn())
        for wid, prio, status in [("a", 10, STATUS_OK), ("b", 20, STATUS_NEEDS_SETUP),
                                  ("c", 30, STATUS_OK), ("d", 40, STATUS_OK),
                                  ("e", 50, STATUS_OK), ("f", 60, STATUS_OK)]:
            self.reg.register(WidgetEntry(id=wid, label=wid, template="stat",
                                          provider=P(status), priority=prio))
        self.layout = HomeLayout(path=self.path, registry=self.reg)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, data):
        with open(self.path, "w") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def test_default_fill_by_priority_skipping_setup(self):
        self.assertEqual(self.layout.placed_ids(), ["a", "c", "d", "e"])
        self.assertFalse(os.path.exists(self.path), "default fill must not write the file")

    def test_saved_layout_filters_unknown_and_keeps_order(self):
        self.write({"version": 1, "slots": 4, "active": "default",
                    "layouts": {"default": ["e", "gone", "a", "a", "b"]}})
        self.assertEqual(self.layout.placed_ids(), ["e", "a", "b"])

    def test_slot_count_caps_placement(self):
        self.write({"slots": 2, "layouts": {"default": ["a", "c", "d"]}})
        self.assertEqual(self.layout.placed_ids(), ["a", "c"])

    def test_wide_widgets_take_two_slots(self):
        self.reg.register(WidgetEntry(id="w", label="w", template="bars", provider=P(),
                                      priority=5, size="wide"))
        self.assertEqual(self.layout.placed_ids(), ["w", "a", "c"])
        self.write({"layouts": {"default": ["a", "c", "w", "d"]}})
        self.assertEqual(self.layout.placed_ids(), ["a", "c", "w"])
        self.write({"layouts": {"default": ["a", "c", "d", "w"]}})
        self.assertEqual(self.layout.placed_ids(), ["a", "c", "d"])   # w no longer fits
        self.write({"layouts": {"default": ["a", "c", "d"]}})
        with self.assertRaises(LayoutError) as cm:
            self.layout.add("w")                                     # 1 slot free, 2 needed
        self.assertEqual(cm.exception.code, 409)
        self.assertEqual(self.layout.add("w", replace="a"), ["w", "c", "d"])
        self.write({"layouts": {"default": ["a", "c", "d", "e"]}})
        with self.assertRaises(LayoutError):
            self.layout.add("w", replace="a")                        # full: swap frees only 1

    def test_one_panel_per_layout_outside_the_strip(self):
        for wid in ("p1", "p2"):
            self.reg.register(WidgetEntry(id=wid, label=wid, template="panel", provider=P(),
                                          priority=1, size="panel"))
        self.assertEqual((self.layout.placed_ids(), self.layout.panel_id()), (["a", "c", "d", "e"], None))
        self.write({"layouts": {"default": ["a", "c", "d", "e"]}})
        self.layout.add("p1")                                   # strip is full: a panel still fits
        self.assertEqual((self.layout.placed_ids(), self.layout.panel_id()), (["a", "c", "d", "e"], "p1"))
        self.layout.add("p2")
        self.assertEqual(self.layout.panel_id(), "p2")
        self.assertNotIn("p1", self.layout.snapshot()["layouts"]["default"])
        self.assertEqual(self.layout.snapshot()["panels"]["default"], "p2")
        self.layout.remove("p2")
        self.assertIsNone(self.layout.panel_id())

    def test_active_and_explicit_mode(self):
        self.write({"active": "night", "layouts": {"default": ["a"], "night": ["f"]}})
        self.assertEqual(self.layout.placed_ids(), ["f"])
        self.assertEqual(self.layout.placed_ids("default"), ["a"])

    def test_missing_mode_falls_back_to_default(self):
        self.write({"active": "morning", "layouts": {"default": ["c"]}})
        self.assertEqual(self.layout.placed_ids(), ["c"])

    def test_empty_saved_layout_stays_empty(self):
        self.write({"layouts": {"default": []}})
        self.assertEqual(self.layout.placed_ids(), [])

    def test_malformed_file_uses_defaults(self):
        self.write("{not json")
        self.assertEqual(self.layout.placed_ids(), ["a", "c", "d", "e"])
        self.write({"layouts": "nope"})
        self.assertEqual(self.layout.placed_ids(), ["a", "c", "d", "e"])


class Clock:
    def __init__(self, dt):
        self.now = dt

    def __call__(self):
        return self.now


class TestHomeLayoutWrites(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "sub", "home_layout.json")
        self.reg = HomeWidgetRegistry(scheduler=lambda fn: fn())
        for wid, prio, status in [("a", 10, STATUS_OK), ("b", 20, STATUS_NEEDS_SETUP),
                                  ("c", 30, STATUS_OK), ("d", 40, STATUS_OK),
                                  ("e", 50, STATUS_OK), ("f", 60, STATUS_OK)]:
            self.reg.register(WidgetEntry(id=wid, label=wid, template="stat",
                                          provider=P(status), priority=prio))
        self.clock = Clock(datetime(2026, 12, 11, 12, 0))
        self.layout = HomeLayout(path=self.path, registry=self.reg, clock=self.clock)
        self.calls = []
        self.layout.add_listener(lambda: self.calls.append(1))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def saved(self):
        with open(self.path) as f:
            return json.load(f)

    def test_first_edit_materializes_default_fill_and_notifies(self):
        self.assertEqual(self.layout.remove("c"), ["a", "d", "e"])
        data = self.saved()
        self.assertEqual(data["layouts"]["default"], ["a", "d", "e"])
        self.assertEqual(data["schedule"], DEFAULT_SCHEDULE)
        self.assertEqual(len(self.calls), 1)

    def test_add_index_full_and_replace(self):
        self.layout.remove("e")
        self.assertEqual(self.layout.add("b", index=0), ["b", "a", "c", "d"])
        with self.assertRaises(LayoutError) as cm:
            self.layout.add("f")
        self.assertEqual(cm.exception.code, 409)
        self.assertEqual(self.layout.add("f", replace="c"), ["b", "a", "f", "d"])
        self.assertEqual(self.layout.add("a"), ["b", "a", "f", "d"])        # already placed: no-op
        with self.assertRaises(LayoutError) as cm:
            self.layout.add("zzz")
        self.assertEqual(cm.exception.code, 404)

    def test_move_and_remove_errors(self):
        self.assertEqual(self.layout.move("e", 0), ["e", "a", "c", "d"])
        self.assertEqual(self.layout.move("e", 99), ["a", "c", "d", "e"])
        with self.assertRaises(LayoutError) as cm:
            self.layout.remove("f")
        self.assertEqual(cm.exception.code, 404)

    def test_uninstalled_ids_are_kept(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as f:
            json.dump({"layouts": {"default": ["gone", "a", "c"]}}, f)
        self.assertEqual(self.layout.move("c", 0), ["c", "a"])
        self.assertEqual(self.saved()["layouts"]["default"], ["c", "a", "gone"])

    def test_modes_start_from_default_copy(self):
        self.layout.remove("e", mode="default")
        self.assertFalse(self.layout.is_customized("night"))
        self.assertEqual(self.layout.placed_ids("night"), ["a", "c", "d"])
        self.assertEqual(self.layout.remove("a", mode="night"), ["c", "d"])
        self.assertEqual(self.layout.placed_ids("default"), ["a", "c", "d"])
        self.assertTrue(self.layout.is_customized("night"))

    def test_schedule_picks_mode_across_midnight(self):
        self.layout.remove("e")                      # materializes the stock schedule
        for hour, expected in [(23, "night"), (2, "night"), (7, "morning"), (12, "default"),
                               (18, "evening"), (21, "evening")]:
            self.clock.now = datetime(2026, 12, 11, hour, 30)
            self.assertEqual(self.layout.current_mode(), expected, hour)

    def test_manual_mode_lasts_until_next_boundary(self):
        self.layout.remove("e")
        self.clock.now = datetime(2026, 12, 11, 12, 0)
        self.assertEqual(self.layout.set_mode("night"), "night")
        self.clock.now = datetime(2026, 12, 11, 17, 59)
        self.assertEqual(self.layout.current_mode(), "night")
        self.clock.now = datetime(2026, 12, 11, 18, 1)       # override expired; schedule says evening
        self.assertEqual(self.layout.current_mode(), "evening")
        self.clock.now = datetime(2026, 12, 12, 9, 30)
        self.assertEqual(self.layout.current_mode(), "default")

    def write_raw(self, data):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as f:
            json.dump(data, f)

    def test_v1_file_gains_evening_window(self):
        self.write_raw({"version": 1, "layouts": {"default": ["a"], "evening": ["c"]},
                        "schedule": {"morning": "06:00-09:00", "night": "22:00-06:00"}})
        self.clock.now = datetime(2026, 12, 11, 19, 0)
        self.assertEqual(self.layout.current_mode(), "evening")
        self.assertEqual(self.layout.placed_ids(), ["c"])
        self.layout.move("a", 0, mode="default")              # any write saves version 2
        data = self.saved()
        self.assertEqual(data["version"], 2)
        self.assertEqual(data["schedule"]["evening"], "18:00-22:00")

    def test_v1_cleared_schedule_stays_cleared(self):
        self.write_raw({"version": 1, "layouts": {"default": ["a"]}, "schedule": {}})
        self.clock.now = datetime(2026, 12, 11, 19, 0)
        self.assertEqual(self.layout.current_mode(), "default")

    def test_v2_without_evening_is_left_alone(self):
        self.write_raw({"version": 2, "layouts": {"default": ["a"]},
                        "schedule": {"night": "22:00-06:00"}})
        self.clock.now = datetime(2026, 12, 11, 19, 0)
        self.assertEqual(self.layout.current_mode(), "default")

    def test_no_schedule_mode_is_sticky(self):
        self.layout.set_schedule({})
        self.layout.set_mode("morning")
        self.clock.now = datetime(2026, 12, 12, 23, 0)
        self.assertEqual(self.layout.current_mode(), "morning")

    def test_schedule_validation(self):
        with self.assertRaises(LayoutError):
            self.layout.set_schedule({"night": "25:00-06:00"})
        with self.assertRaises(LayoutError):
            self.layout.set_schedule({"default": "06:00-09:00"})
        self.assertEqual(self.layout.set_schedule({"night": "21:00-05:30", "morning": ""}),
                         {"night": "21:00-05:30"})

    def test_snapshot(self):
        snap = self.layout.snapshot()
        self.assertFalse(snap["saved"])
        self.assertEqual(snap["layouts"]["default"], ["a", "c", "d", "e"])
        self.layout.remove("a", mode="morning")
        snap = self.layout.snapshot()
        self.assertTrue(snap["saved"])
        self.assertEqual(snap["customized"], ["default", "morning"])


class TestSchedulePure(unittest.TestCase):
    def test_windows(self):
        self.assertEqual(parse_window("22:00-06:00"), (1320, 360))
        self.assertIsNone(parse_window("6-9"))
        self.assertIsNone(parse_window("06:00-06:00"))
        self.assertTrue(in_window((1320, 360), 0))
        self.assertFalse(in_window((1320, 360), 720))

    def test_next_boundary(self):
        now = datetime(2026, 12, 11, 23, 0)
        self.assertEqual(next_boundary(DEFAULT_SCHEDULE, now), datetime(2026, 12, 12, 6, 0))
        self.assertIsNone(next_boundary({}, now))


if __name__ == "__main__":
    unittest.main()
