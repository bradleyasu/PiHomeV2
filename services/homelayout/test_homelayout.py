"""Headless unit tests for services.homelayout (read path + default fill).

Run:  venv/bin/python -m unittest services.homelayout.test_homelayout
"""

import json
import os
import shutil
import tempfile
import unittest

from services.homelayout.homelayout import HomeLayout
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


if __name__ == "__main__":
    unittest.main()
