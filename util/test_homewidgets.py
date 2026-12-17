"""Headless unit tests for util.homewidgets (registry, templates, discovery).

No Kivy: the registry gets an immediate scheduler instead of Kivy's Clock.

Run:  venv/bin/python -m unittest util.test_homewidgets
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import unittest

from util.homewidgets import (
    HomeWidgetProvider, HomeWidgetRegistry, WidgetEntry,
    STATUS_NEEDS_SETUP, STATUS_OFFLINE, STATUS_OK,
    ascii_text, chip_content, load_home_widgets, panel_content, validate_declaration,
)


class FakeProvider(HomeWidgetProvider):
    def __init__(self, payload=None, status=STATUS_OK):
        self.payload = payload if payload is not None else {"key": "x", "value": "1"}
        self._status = status
        self.calls = []

    def snapshot(self):
        return self.payload

    def status(self):
        return self._status

    def on_visible(self):
        self.calls.append("visible")

    def on_hidden(self):
        self.calls.append("hidden")


class Broken(HomeWidgetProvider):
    def snapshot(self):
        raise RuntimeError("boom")


def entry(wid, provider=None, priority=100, template="stat"):
    return WidgetEntry(id=wid, label=wid.title(), template=template,
                       provider=provider or FakeProvider(), priority=priority)


class RegistryTestCase(unittest.TestCase):
    def setUp(self):
        self.scheduled = []
        # Deferred scheduler: lets a test count how many flushes were queued.
        self.reg = HomeWidgetRegistry(scheduler=self.scheduled.append)
        self.events = []
        self.reg.add_listener(lambda kind, ids: self.events.append((kind, ids)))

    def run_scheduled(self):
        jobs, self.scheduled[:] = list(self.scheduled), []
        for job in jobs:
            job()


class TestRegistration(RegistryTestCase):
    def test_register_notifies_and_lists_by_priority(self):
        self.reg.register(entry("b", priority=20))
        self.reg.register(entry("a", priority=20))
        self.reg.register(entry("c", priority=5))
        self.assertEqual([e.id for e in self.reg.list()], ["c", "a", "b"])
        self.assertEqual(self.events[0], ("registered", ["b"]))

    def test_duplicate_id_rejected(self):
        self.assertTrue(self.reg.register(entry("a")))
        self.assertFalse(self.reg.register(entry("a")))
        self.assertEqual(len(self.reg.list()), 1)

    def test_provider_gets_its_id(self):
        p = FakeProvider()
        self.reg.register(entry("cal.next", p))
        self.assertEqual(p.widget_id, "cal.next")


class TestReading(RegistryTestCase):
    def test_broken_snapshot_is_offline(self):
        self.reg.register(entry("bad", Broken()))
        self.assertEqual(self.reg.read("bad"), (STATUS_OFFLINE, None))

    def test_non_ok_status_has_no_payload(self):
        self.reg.register(entry("s", FakeProvider(status=STATUS_NEEDS_SETUP)))
        self.assertEqual(self.reg.read("s"), (STATUS_NEEDS_SETUP, None))

    def test_unknown_status_is_offline(self):
        self.reg.register(entry("s", FakeProvider(status="weird")))
        self.assertEqual(self.reg.status_of("s"), STATUS_OFFLINE)

    def test_non_dict_snapshot_is_offline(self):
        self.reg.register(entry("s", FakeProvider(payload=["nope"])))
        self.assertEqual(self.reg.read("s")[0], STATUS_OFFLINE)


class TestPublish(RegistryTestCase):
    def test_burst_coalesces_into_one_flush(self):
        p = FakeProvider()
        self.reg.register(entry("a", p))
        for _ in range(5):
            p.publish()
        self.assertEqual(len(self.scheduled), 1)
        self.run_scheduled()
        self.assertEqual(self.events[-1], ("updated", ["a"]))

    def test_unchanged_snapshot_is_silent(self):
        p = FakeProvider()
        self.reg.register(entry("a", p))
        p.publish(); self.run_scheduled()
        count = len(self.events)
        p.publish(); self.run_scheduled()
        self.assertEqual(len(self.events), count)
        p.payload = {"key": "x", "value": "2"}
        p.publish(); self.run_scheduled()
        self.assertEqual(self.events[-1], ("updated", ["a"]))

    def test_remember_suppresses_first_identical_flush(self):
        p = FakeProvider()
        self.reg.register(entry("a", p))
        self.reg.remember("a", self.reg.read("a"))
        p.publish(); self.run_scheduled()
        self.assertNotIn(("updated", ["a"]), self.events)

    def test_publish_from_threads(self):
        p = FakeProvider()
        self.reg.register(entry("a", p))
        threads = [threading.Thread(target=p.publish) for _ in range(20)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(len(self.scheduled), 1)

    def test_unregistered_provider_publish_is_noop(self):
        FakeProvider().publish()  # no registry: must not raise


class TestVisibility(RegistryTestCase):
    def test_visible_and_hidden_calls(self):
        a, b = FakeProvider(), FakeProvider()
        self.reg.register(entry("a", a))
        self.reg.register(entry("b", b))
        self.reg.set_visible(["a", "b", "ghost"])
        self.assertEqual(self.reg.visible, {"a", "b"})
        self.reg.set_visible(["b"])
        self.assertEqual(a.calls, ["visible", "hidden"])
        self.assertEqual(b.calls, ["visible"])
        self.reg.set_visible([])
        self.assertEqual(b.calls, ["visible", "hidden"])

    def test_refresh_visible_marks_only_visible(self):
        self.reg.register(entry("a"))
        self.reg.register(entry("b"))
        self.reg.set_visible(["a"])
        self.reg.refresh_visible()
        self.assertEqual(self.reg._dirty, {"a"})


class TestChipContent(unittest.TestCase):
    def test_stat(self):
        c = chip_content("stat", STATUS_OK, {"key": "power", "value": "1.2", "unit": "kW"})
        self.assertEqual((c["key"], c["value"], c["progress"]), ("POWER", "1.2 kW", None))

    def test_progress_clamps_and_captions(self):
        c = chip_content("progress", STATUS_OK, {"key": "printer", "percent": 150, "caption": "38 min left"})
        self.assertEqual(c["progress"], 1.0)
        self.assertEqual(c["value"], "38 min left")
        c = chip_content("progress", STATUS_OK, {"key": "p", "percent": "42"})
        self.assertEqual(c["value"], "42%")

    def test_list_uses_first_row(self):
        c = chip_content("list", STATUS_OK, {"key": "bus", "rows": [{"label": "71C", "value": "4 min"}, "x"]})
        self.assertEqual(c["value"], "71C - 4 min")
        c = chip_content("list", STATUS_OK, {"key": "next", "rows": [], "empty": "Nothing scheduled"})
        self.assertEqual(c["value"], "Nothing scheduled")

    def test_setup_and_offline_use_label(self):
        c = chip_content("stat", STATUS_NEEDS_SETUP, None, label="Power now")
        self.assertEqual((c["key"], c["value"], c["tone"]), ("POWER NOW", "Set up in Settings", "warn"))
        self.assertEqual(chip_content("stat", STATUS_OFFLINE, None, label="x")["value"], "Offline")

    def test_bad_tone_falls_back(self):
        self.assertEqual(chip_content("stat", STATUS_OK, {"value": 1, "tone": "neon"})["tone"], "accent")

    def test_ascii_text(self):
        self.assertEqual(ascii_text("34° · Snow… ☃"), "34 - Snow...")


class TestValidation(unittest.TestCase):
    def good(self, **kw):
        d = {"id": "a.b", "label": "A", "template": "stat", "provider": "widgets.a"}
        d.update(kw)
        return d

    def test_good(self):
        self.assertIsNone(validate_declaration(self.good()))
        self.assertIsNone(validate_declaration(self.good(tap={"event": {"type": "toast"}})))

    def test_bad(self):
        self.assertIn("provider", validate_declaration(self.good(provider="")))
        self.assertIn("not available", validate_declaration(self.good(template="custom")))
        self.assertIn("unknown", validate_declaration(self.good(template="pie")))
        self.assertIn("tap", validate_declaration(self.good(tap="screen")))
        self.assertIsNotNone(validate_declaration("nope"))


class TestDiscovery(unittest.TestCase):
    """Builds a throwaway screens/ package on sys.path and loads it."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.pkg = f"hwtest_{os.getpid()}"
        sys.path.insert(0, self.root)
        self.reg = HomeWidgetRegistry(scheduler=lambda fn: fn())

    def tearDown(self):
        sys.path.remove(self.root)
        for name in list(sys.modules):
            if name == "screens" or name.startswith("screens."):
                if getattr(sys.modules[name], "__file__", "") and sys.modules[name].__file__.startswith(self.root):
                    del sys.modules[name]
        shutil.rmtree(self.root, ignore_errors=True)

    def make_screen(self, name, manifest, provider_src=None):
        d = os.path.join(self.root, "screens", name)
        os.makedirs(os.path.join(d, "widgets"), exist_ok=True)
        with open(os.path.join(d, "manifest.json"), "w") as f:
            json.dump(manifest, f)
        if provider_src is not None:
            with open(os.path.join(d, "widgets", "w.py"), "w") as f:
                f.write(provider_src)

    def load(self):
        # Make sure our temp tree, not the real project, answers "screens.*".
        for name in list(sys.modules):
            if name == "screens" or name.startswith("screens."):
                del sys.modules[name]
        return load_home_widgets(os.path.join(self.root, "screens", "*", "manifest.json"), self.reg)

    SRC = ("from util.homewidgets import HomeWidgetProvider\n"
           "class W(HomeWidgetProvider):\n"
           "    def snapshot(self):\n"
           "        return {'key': 'k', 'value': 'v'}\n")

    def test_loads_enabled_and_skips_disabled(self):
        decl = {"id": "one.w", "label": "W", "template": "stat", "provider": "widgets.w"}
        self.make_screen("One", {"id": "_one", "widgets": [decl]}, self.SRC)
        decl2 = dict(decl, id="two.w")
        self.make_screen("Two", {"id": "_two", "disabled": True, "widgets": [decl2]}, self.SRC)
        ids = self.load()
        self.assertEqual(ids, ["one.w"])
        e = self.reg.get("one.w")
        self.assertEqual(e.tap, {"screen": "_one"})
        self.assertEqual(self.reg.read("one.w"), (STATUS_OK, {"key": "k", "value": "v"}))

    def test_bad_provider_does_not_stop_others(self):
        good = {"id": "a.w", "label": "W", "template": "stat", "provider": "widgets.w"}
        bad = {"id": "a.missing", "label": "M", "template": "stat", "provider": "widgets.missing"}
        self.make_screen("A", {"id": "_a", "widgets": [bad, good]}, self.SRC)
        self.assertEqual(self.load(), ["a.w"])

    def test_module_level_provider_instance(self):
        src = self.SRC + "PROVIDER = W()\n"
        decl = {"id": "p.w", "label": "W", "template": "stat", "provider": "widgets.w", "tap": {"screen": "_x"}}
        self.make_screen("P", {"id": "_p", "widgets": [decl]}, src)
        self.assertEqual(self.load(), ["p.w"])
        self.assertEqual(self.reg.get("p.w").tap, {"screen": "_x"})


class GraphicTemplatesTest(unittest.TestCase):
    def test_timeline(self):
        c = chip_content("timeline", STATUS_OK, {
            "key": "next hour", "note": "shaded = too soon", "shade": 6, "ticks": 3,
            "marks": [{"at": 30, "label": "71A", "color": "#dd1133"}, {"at": 4, "label": "75", "tone": "good"},
                      {"at": 75, "label": "late"}, {"at": "x"}, "junk"]})
        g = c["graphic"]
        self.assertEqual((c["key"], c["aside"], g["kind"], g["ticks"]), ("NEXT HOUR", "shaded = too soon", "timeline", 3))
        self.assertAlmostEqual(g["shade"], 0.1)
        self.assertEqual([(round(f, 3), l, t) for f, l, _c, t in g["marks"]], [(0.067, "75", "good"), (0.5, "71A", None)])
        self.assertIsNotNone(g["marks"][1][2])

    def test_timeline_range_and_empty_fallback(self):
        g = chip_content("timeline", STATUS_OK, {"range": [600, 1200], "marks": [{"at": 900}]})["graphic"]
        self.assertEqual(g["marks"][0][0], 0.5)
        c = chip_content("timeline", STATUS_OK, {"key": "today", "marks": [], "empty": "Nothing today"})
        self.assertEqual((c["graphic"], c["value"]), (None, "Nothing today"))

    def test_bars(self):
        c = chip_content("bars", STATUS_OK, {"key": "power", "value": "6.4", "unit": "kW", "bars": [1, 2, "x", -3, 4]})
        self.assertEqual(c["graphic"], {"kind": "bars", "bars": [0.25, 0.5, 0.0, 1.0]})
        self.assertEqual((c["aside"], c["aside_strong"]), ("6.4 kW", True))
        self.assertEqual(len(chip_content("bars", STATUS_OK, {"bars": list(range(100))})["graphic"]["bars"]), 48)
        self.assertIsNone(chip_content("bars", STATUS_OK, {"value": "1", "bars": [3]})["graphic"])

    def test_track_chip(self):
        c = chip_content("track", STATUS_OK, {"key": "3 stops away", "note": "Leave in 4 min",
                                              "lead": {"text": "71A", "color": "#DC143C"},
                                              "track": {"stops": 7, "at": 3.5}, "value": "3 stops away"})
        g = c["graphic"]
        self.assertEqual((g["kind"], g["key"], g["note"], g["stops"], g["at"], g["lead"][0]),
                         ("track", "3 STOPS AWAY", "Leave in 4 min", 7, 3.5, "71A"))
        c = chip_content("track", STATUS_OK, {"key": "Stops away", "value": "Not live yet"})
        self.assertIsNone(c["graphic"])                 # falls back to the value line
        self.assertEqual(c["value"], "Not live yet")

    def test_segments(self):
        g = chip_content("segments", STATUS_OK, {"value": "1h left", "total": 5, "done": 3, "active": True})["graphic"]
        self.assertEqual(g, {"kind": "segments", "total": 5, "done": 3, "active": True})
        g = chip_content("segments", STATUS_OK, {"total": 40, "done": 99, "active": True})["graphic"]
        self.assertEqual((g["total"], g["done"], g["active"]), (12, 12, False))
        self.assertIsNone(chip_content("segments", STATUS_OK, {"total": 0})["graphic"])

    def test_no_graphic_when_offline(self):
        self.assertIsNone(chip_content("bars", "offline", {"bars": [1, 2]})["graphic"])

    def test_size_validation(self):
        base = {"id": "x", "label": "X", "template": "bars", "provider": "w.p"}
        self.assertIsNone(validate_declaration(dict(base, size="wide")))
        self.assertIn("panel", validate_declaration(dict(base, size="panel")))
        self.assertIsNone(validate_declaration(dict(base, template="panel", size="panel")))
        self.assertIn("panel", validate_declaration(dict(base, template="panel")))
        self.assertIn("unknown size", validate_declaration(dict(base, size="huge")))
        e = WidgetEntry(id="x", label="X", template="bars", provider=None, size="wide")
        self.assertEqual((e.units, e.to_dict()["size"]), (2, "wide"))
        self.assertEqual(WidgetEntry(id="y", label="Y", template="stat", provider=None, size="odd").units, 1)


class PanelContentTest(unittest.TestCase):
    def test_panel_hide(self):
        self.assertTrue(panel_content(STATUS_OK, {"title": "Off", "hide": True})["hidden"])
        self.assertFalse(panel_content(STATUS_OK, {"title": "On"})["hidden"])
        self.assertFalse(panel_content(STATUS_OK, {"title": "x", "hide": "yes"})["hidden"])
        # Setup and offline states always show, so the user can see what's wrong.
        self.assertFalse(panel_content(STATUS_NEEDS_SETUP, {"hide": True})["hidden"])

    def test_full_panel(self):
        c = panel_content(STATUS_OK, {
            "key": "prt - leave in", "badge": {"text": "Live"}, "hero": "13", "hero_unit": "min",
            "lead": {"text": "75", "color": "#5E9732"}, "title": "South Side Works",
            "subtitle": "7 min walk", "track": {"stops": 20, "at": 99, "left": "Bus is 4 stops away", "right": "Your stop"},
            "rows": [{"lead": {"text": "87"}, "label": "Downtown", "value": "21 min", "sub": "leave in"},
                     {"label": "", "value": ""}, "junk", {"label": "A"}, {"label": "B"}, {"label": "C"}]})
        self.assertEqual((c["key"], c["badge"], c["hero"], c["hero_unit"], c["title"]),
                         ("PRT - LEAVE IN", ("Live", "good"), "13", "min", "South Side Works"))
        self.assertEqual(c["lead"][0], "75")
        self.assertEqual(c["track"], {"stops": 8, "at": 7.0, "left": "Bus is 4 stops away", "right": "Your stop"})
        self.assertEqual([r["label"] for r in c["rows"]], ["Downtown", "A", "B"])

    def test_states_and_fallbacks(self):
        self.assertEqual(panel_content(STATUS_NEEDS_SETUP, None, "PRT")["title"], "Set up in Settings")
        self.assertEqual(panel_content(STATUS_OFFLINE, None, "PRT")["title"], "Offline")
        c = panel_content(STATUS_OK, {"empty": "No buses soon", "track": {"stops": 1, "at": 0}})
        self.assertEqual((c["title"], c["track"], c["hero_unit"]), ("No buses soon", None, ""))


if __name__ == "__main__":
    unittest.main()


class ChipExtrasTest(unittest.TestCase):
    """Optional payload extras (lead, ring, spark, ring-style progress, peek rows)."""

    def test_plain_payload_has_no_extras(self):
        c = chip_content("stat", STATUS_OK, {"key": "power", "value": "6.4", "unit": "kW"})
        self.assertEqual((c["key"], c["value"], c["progress"]), ("POWER", "6.4 kW", None))
        self.assertEqual((c["lead"], c["ring"], c["spark"], c["rows"]), (None, None, [], []))

    def test_lead_and_ring(self):
        c = chip_content("stat", STATUS_OK, {"key": "Leave in", "value": "South Side",
                                             "lead": {"text": "75", "color": "#669933"},
                                             "ring": {"frac": 1.7, "text": "1300"}})
        self.assertEqual(c["lead"][0], "75")
        self.assertAlmostEqual(c["lead"][1][1], 0.6)
        self.assertEqual(c["ring"], (1.0, "130"))

    def test_bad_extras_are_dropped(self):
        c = chip_content("stat", STATUS_OK, {"value": "x", "lead": {"text": ""}, "ring": {"frac": "nope"},
                                             "spark": [1], "rows": "nope"})
        self.assertEqual((c["lead"], c["ring"], c["spark"], c["rows"]), (None, None, [], []))
        self.assertIsNone(chip_content("stat", STATUS_OK, {"lead": {"text": "75", "color": "green"}})["lead"][1])

    def test_progress_ring_style(self):
        c = chip_content("progress", STATUS_OK, {"percent": 62, "caption": "1h 12m left", "style": "ring"})
        self.assertEqual((c["progress"], c["ring"]), (None, (0.62, "62")))
        self.assertEqual(chip_content("progress", STATUS_OK, {"percent": 62})["progress"], 0.62)

    def test_spark_scaled_and_thinned(self):
        c = chip_content("stat", STATUS_OK, {"value": "6", "spark": [2, "x", 4, 6], "spark_label": "1 hr"})
        self.assertEqual((c["spark"], c["spark_label"]), ([0.0, 0.5, 1.0], "1 hr"))
        many = chip_content("stat", STATUS_OK, {"value": "6", "spark": list(range(200))})["spark"]
        self.assertEqual((len(many), many[-1]), (48, 1.0))

    def test_peek_rows(self):
        c = chip_content("list", STATUS_OK, {"rows": [{"label": "South Side", "value": "13 min",
                                                       "lead": {"text": "75", "color": "#669933"}},
                                                      "Plain row", {"label": ""}] + ["r"] * 9})
        self.assertEqual(c["value"], "South Side - 13 min")
        self.assertEqual(len(c["rows"]), 6)
        self.assertEqual(c["rows"][1], {"lead": None, "label": "Plain row", "value": ""})

    def test_extras_ignored_when_not_ok(self):
        c = chip_content("stat", STATUS_NEEDS_SETUP, {"ring": {"frac": 0.5}, "rows": ["a"]}, "PRT")
        self.assertEqual((c["value"], c["ring"], c["rows"]), ("Set up in Settings", None, []))


class TestPeekActionsAndPanelArt(RegistryTestCase):
    def test_actions_parsed(self):
        c = chip_content("progress", STATUS_OK, {"percent": 10, "actions": [
            {"id": "previous", "icon": "skip_previous"},
            {"id": "toggle", "icon": "pause", "primary": True},
            {"id": "bad", "icon": "no_such_icon_name"},
            {"id": "next", "icon": "skip_next"},
            {"id": "fourth", "icon": "stop"}]}, "S")
        self.assertEqual([a["id"] for a in c["actions"]], ["previous", "toggle", "next"])
        self.assertEqual([a["primary"] for a in c["actions"]], [False, True, False])
        self.assertTrue(all(len(a["glyph"]) == 1 for a in c["actions"]))
        self.assertEqual(chip_content("stat", STATUS_OK, {"value": 1}, "S")["actions"], [])
        self.assertEqual(chip_content("stat", STATUS_NEEDS_SETUP, {"actions": [{"id": "a", "icon": "pause"}]},
                                      "S")["actions"], [])

    def test_panel_actions_with_labels(self):
        c = panel_content(STATUS_OK, {"title": "Vinyl", "actions": [
            {"id": "scene:vinyl", "icon": "album", "label": "Vinyl", "primary": True},
            {"id": "scene:air", "icon": "airplay", "label": "AirPlay → now"},
            {"id": "power", "icon": "power_settings_new"}]}, "S")
        self.assertEqual([a["id"] for a in c["actions"]], ["scene:vinyl", "scene:air", "power"])
        self.assertEqual([a["label"] for a in c["actions"]], ["Vinyl", "AirPlay -> now", ""])
        self.assertTrue(c["actions"][0]["primary"])
        self.assertEqual(panel_content(STATUS_OK, {"title": "x"}, "S")["actions"], [])
        self.assertEqual(panel_content(STATUS_NEEDS_SETUP, {"actions": [{"id": "a", "icon": "add"}]},
                                       "S")["actions"], [])

    def test_act_reaches_provider(self):
        class Acts(FakeProvider):
            def __init__(self):
                super().__init__()
                self.got = []

            def on_action(self, aid):
                self.got.append(aid)
                return True

        p = Acts()
        self.reg.register(entry("a.b", provider=p))
        self.assertTrue(self.reg.act("a.b", "toggle"))
        self.assertEqual(p.got, ["toggle"])
        self.assertFalse(self.reg.act("missing", "toggle"))
        class Raises(FakeProvider):
            def on_action(self, aid):
                raise RuntimeError("boom")

        self.reg.register(entry("c.d", provider=Raises()))
        self.assertFalse(self.reg.act("c.d", "toggle"))       # logged, never raised

    def test_panel_art_and_progress(self):
        c = panel_content(STATUS_OK, {"title": "Song", "art": "cache/spotify_art/a.jpg", "progress": 0.4})
        self.assertEqual((c["art"], c["progress"]), ("cache/spotify_art/a.jpg", 0.4))
        for bad in ("https://i.scdn.co/a.jpg", "../secret.jpg", "cache/a.txt", 5, ""):
            self.assertEqual(panel_content(STATUS_OK, {"title": "S", "art": bad})["art"], "", bad)
        self.assertIsNone(panel_content(STATUS_OK, {"title": "S"})["progress"])
        self.assertEqual(panel_content(STATUS_OK, {"title": "S", "progress": 3})["progress"], 1.0)


class PairAndMapTest(unittest.TestCase):
    def test_pair_chip(self):
        payload = {"key": "PRT", "value": "4 min / 11 min",
                   "halves": [{"key": "to downtown", "lead": {"text": "71A", "color": "#D8123A"}, "value": "4 min",
                               "sub": "then 19"}, {"key": "TO SOUTH SIDE", "value": "11 min"}]}
        c = chip_content("pair", STATUS_OK, payload)
        g = c["graphic"]
        self.assertEqual((g["kind"], g["halves"][0]["key"], g["halves"][0]["lead"][0], g["halves"][1]["sub"]),
                         ("pair", "TO DOWNTOWN", "71A", ""))
        self.assertEqual(c["value"], "4 min / 11 min")
        self.assertIsNone(chip_content("pair", STATUS_OK, {"value": "x", "halves": [{}]})["graphic"])

    def test_panel_map_and_long_hero(self):
        from util.homewidgets import fit_map, parse_map
        m = {"lines": [{"points": [[0, 0], [10, 5]], "color": "#DC143C"}, {"points": [[1, 1]]}],
             "marks": [{"at": [10, 5], "kind": "place", "label": "You"}, {"at": [3, 1], "kind": "bogus"},
                       {"at": "x"}]}
        c = panel_content(STATUS_OK, {"title": "T", "hero": "12:45", "map": m})
        self.assertEqual(c["hero"], "12:45")
        self.assertEqual(len(c["map"]["lines"]), 1)
        self.assertEqual([mk[2] for mk in c["map"]["marks"]], ["place", "stop"])
        f = fit_map(c["map"], 220, 120, 10)
        self.assertEqual(f(0, 0), (10.0, 10.0))
        x, y = f(10, 5)
        self.assertAlmostEqual(x, 210.0)
        self.assertIsNone(parse_map({"lines": []}))
        self.assertIsNone(panel_content(STATUS_OK, {"title": "T"})["map"])

    def test_panel_map_dots_have_their_own_limit(self):
        from util.homewidgets import MAX_MAP_DOTS, MAX_MAP_MARKS, parse_map
        marks = [{"at": [i, 0], "kind": "dot"} for i in range(MAX_MAP_DOTS + 5)]
        marks += [{"at": [i, 1], "kind": "stop"} for i in range(MAX_MAP_MARKS + 5)]
        m = parse_map({"lines": [{"points": [[0, 0], [1, 1]]}], "marks": marks})
        kinds = [mk[2] for mk in m["marks"]]
        self.assertEqual((kinds.count("dot"), kinds.count("stop")), (MAX_MAP_DOTS, MAX_MAP_MARKS))


if __name__ == "__main__":
    unittest.main()
