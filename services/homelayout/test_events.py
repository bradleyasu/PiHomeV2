"""Headless tests for the home layout events (events/homelayoutevents.py).

Run:  venv/bin/python -m unittest services.homelayout.test_events
"""

import os
import shutil
import tempfile
import unittest
from datetime import datetime
from unittest import mock

import events.homelayoutevents as ev
from services.homelayout.homelayout import HomeLayout
from util.homewidgets import HomeWidgetProvider, HomeWidgetRegistry, WidgetEntry


class P(HomeWidgetProvider):
    pass


class TestLayoutEvents(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.reg = HomeWidgetRegistry(scheduler=lambda fn: fn())
        for i, wid in enumerate(["a.x", "b.x", "c.x", "d.x", "e.x"]):
            self.reg.register(WidgetEntry(id=wid, label=wid.upper(), template="stat",
                                          provider=P(), priority=i))
        self.layout = HomeLayout(path=os.path.join(self.tmp, "l.json"), registry=self.reg,
                                 clock=lambda: datetime(2026, 12, 11, 12, 0))
        self.p1 = mock.patch.object(ev, "_layout", lambda: self.layout)
        self.p2 = mock.patch("util.homewidgets.HOME_WIDGETS", self.reg)
        self.p1.start(); self.p2.start()

    def tearDown(self):
        self.p1.stop(); self.p2.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_list(self):
        r = ev.HomeWidgetsListEvent().execute()
        self.assertEqual(r["code"], 200)
        self.assertEqual(r["body"]["count"], 5)
        placed = {w["id"]: w["placed"] for w in r["body"]["widgets"]}
        self.assertEqual(placed["a.x"], ["default", "morning", "evening", "night"])
        self.assertEqual(placed["e.x"], [])

    def test_add_full_then_replace_then_move_remove(self):
        r = ev.HomeWidgetAddEvent(id="e.x").execute()
        self.assertEqual(r["code"], 409)
        r = ev.HomeWidgetAddEvent(id="e.x", replace="b.x").execute()
        self.assertEqual(r["body"]["layout"]["layouts"]["default"], ["a.x", "e.x", "c.x", "d.x"])
        r = ev.HomeWidgetMoveEvent(id="d.x", index="0").execute()
        self.assertEqual(r["body"]["layout"]["layouts"]["default"][0], "d.x")
        r = ev.HomeWidgetRemoveEvent(id="a.x", mode="night").execute()
        self.assertEqual(r["body"]["layout"]["layouts"]["night"], ["d.x", "e.x", "c.x"])
        self.assertEqual(ev.HomeWidgetRemoveEvent(id="zz").execute()["code"], 404)

    def test_validation(self):
        self.assertEqual(ev.HomeWidgetAddEvent().execute()["code"], 400)
        self.assertEqual(ev.HomeWidgetMoveEvent(id="a.x").execute()["code"], 400)
        self.assertEqual(ev.HomeWidgetMoveEvent(id="a.x", index="x").execute()["code"], 400)
        self.assertEqual(ev.HomeWidgetAddEvent(id="a.x", mode="weekend").execute()["code"], 400)
        self.assertEqual(ev.HomeLayoutModeEvent().execute()["code"], 400)
        self.assertEqual(ev.HomeLayoutGetEvent(mode="weekend").execute()["code"], 400)

    def test_mode_and_schedule(self):
        r = ev.HomeLayoutModeEvent(mode="night").execute()
        self.assertEqual((r["code"], r["body"]["layout"]["mode"]), (200, "night"))
        r = ev.HomeLayoutModeEvent(schedule={"night": "bad"}).execute()
        self.assertEqual(r["code"], 400)
        r = ev.HomeLayoutModeEvent(schedule={"morning": "", "night": "21:00-06:00"}).execute()
        self.assertEqual(r["body"]["layout"]["schedule"], {"night": "21:00-06:00"})

    def test_get(self):
        r = ev.HomeLayoutGetEvent(mode="morning").execute()
        self.assertEqual(r["body"]["ids"], ["a.x", "b.x", "c.x", "d.x"])

    def test_registered_with_factory(self):
        from events.pihomeevent import PihomeEventFactory
        types = PihomeEventFactory._build_event_registry()
        for t in ("home_widgets_list", "home_layout_get", "home_widget_add",
                  "home_widget_remove", "home_widget_move", "home_layout_mode"):
            self.assertIn(t, types)


if __name__ == "__main__":
    unittest.main()
