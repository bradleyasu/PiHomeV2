"""Tests for the app menu model. Run: venv/bin/python -m unittest composites/AppMenu/test_appmodel.py"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from composites.AppMenu import appmodel as am  # noqa: E402


def glyphs(name):
    return {"print": "P", "apps": "A", "music_note": "M"}.get(name, "")


class EntryTest(unittest.TestCase):
    def test_reads_new_fields(self):
        e = am.entry_from_manifest("BambuLab", {"id": "_bambu", "label": "Bambu", "glyph": "print",
                                                "category": "Devices", "index": 3})
        self.assertEqual((e.glyph, e.category, e.index, e.icon_style), ("print", "devices", 3, "glyph"))

    def test_settings_icon_is_the_fallback_glyph(self):
        e = am.entry_from_manifest("X", {"id": "_x", "label": "X", "settingsIcon": "bolt"})
        self.assertEqual(e.glyph, "bolt")
        e = am.entry_from_manifest("X", {"id": "_x", "label": "X", "settingsIcon": "bolt", "glyph": "home"})
        self.assertEqual(e.glyph, "home")

    def test_unknown_category_and_style(self):
        e = am.entry_from_manifest("X", {"id": "_x", "category": "games", "iconStyle": "neon", "index": "x"})
        self.assertEqual((e.category, e.icon_style, e.index, e.label), ("more", "glyph", 9999, "_x"))

    def test_no_id(self):
        self.assertIsNone(am.entry_from_manifest("X", {"label": "X"}))


class IconTest(unittest.TestCase):
    def test_glyph(self):
        e = am.AppEntry("_b", "B", glyph="print", icon="screens/B/icon.png")
        self.assertEqual(am.resolve_icon(e, glyphs, lambda p: True), ("glyph", "P"))

    def test_brand_uses_the_image(self):
        e = am.AppEntry("_s", "S", glyph="music_note", icon="screens/S/icon.png", icon_style="brand")
        self.assertEqual(am.resolve_icon(e, glyphs, lambda p: True), ("brand", "screens/S/icon.png"))

    def test_brand_falls_back_to_the_glyph(self):
        e = am.AppEntry("_s", "S", glyph="music_note", icon="screens/S/icon.png", icon_style="brand")
        self.assertEqual(am.resolve_icon(e, glyphs, lambda p: False), ("glyph", "M"))
        e.icon = "https://cdn.example/icon.png"
        self.assertEqual(am.resolve_icon(e, glyphs, lambda p: True), ("glyph", "M"))

    def test_unknown_glyph_gets_the_default(self):
        e = am.AppEntry("_x", "X", glyph="nope")
        self.assertEqual(am.resolve_icon(e, glyphs, lambda p: True), ("glyph", "A"))


class OrderTest(unittest.TestCase):
    def test_groups_then_index(self):
        es = [am.AppEntry("_s", "Settings", category="system", index=1),
              am.AppEntry("_l", "LIFX", category="devices", index=20),
              am.AppEntry("_h", "HA", category="devices", index=10),
              am.AppEntry("_z", "Zed"),
              am.AppEntry("_home", "Home", category="system"),
              am.AppEntry("_p", "Prompt", hidden=True)]
        self.assertEqual([e.id for e in am.menu_entries(es)], ["_h", "_l", "_s", "_z"])

    def test_menu_alphabetical_within_a_group(self):
        es = [am.AppEntry("_v", "Vestaboard", category="devices", index=1),
              am.AppEntry("_a", "automations", category="devices", index=60),
              am.AppEntry("_p", "Pi Hole", category="devices", index=8),
              am.AppEntry("_t", "Timers", category="plan", index=2)]
        self.assertEqual([e.id for e in am.menu_entries(es)], ["_a", "_p", "_v", "_t"])

    def test_columns(self):
        self.assertEqual(am.grid_columns(23), 8)
        self.assertEqual(am.grid_columns(30), 10)
        self.assertEqual(am.grid_columns(80), 12)


class NavigationTest(unittest.TestCase):
    def test_recents(self):
        r = am.push_recent([], "_bus")
        r = am.push_recent(r, "_timers")
        r = am.push_recent(r, "_bus")
        r = am.push_recent(r, "_home")
        self.assertEqual(r, ["_bus", "_timers"])
        self.assertEqual(am.push_recent(r, "_gone", valid={"_bus"}), r)
        self.assertEqual(len(am.push_recent([str(i) for i in range(8)], "x")), 8)

    def test_back(self):
        valid = {"_home", "_bus", "_cal"}
        h = am.push_history([], "_home", "_bus", valid)
        h = am.push_history(h, "_bus", "_cal", valid)
        self.assertEqual(h, ["_home", "_bus"])
        target, h = am.pop_back(h, "_cal", valid)
        self.assertEqual(target, "_bus")
        h = am.push_history(h, "_cal", "_bus", valid)   # Back itself doesn't push
        self.assertEqual(am.pop_back(["_home"], "_bus", valid), ("_home", []))

    def test_back_skips_prompts_and_falls_back_home(self):
        valid = {"_home", "_bus"}
        h = am.push_history([], "_timerdone", "_bus", valid)
        self.assertEqual(h, [])
        self.assertEqual(am.pop_back(h, "_bus", valid), ("_home", []))

    def test_home_clears_history(self):
        self.assertEqual(am.push_history(["_bus"], "_cal", "_home"), [])

    def test_recent_entries_skip_current(self):
        by_id = {i: am.AppEntry(i, i) for i in ("_a", "_b", "_c")}
        self.assertEqual([e.id for e in am.recent_entries(["_a", "_b", "_x", "_c"], by_id, current="_b")],
                         ["_a", "_c"])


class StatusTest(unittest.TestCase):
    def test_picks_first_chip(self):
        ws = [("bus.timeline", "Bus", "wide", 10), ("bus.next", "Bus", "chip", 30),
              ("bus.panel", "Bus", "panel", 1), ("cal.next", "Calendar", "chip", 5)]
        self.assertEqual(am.status_widget(ws, "Bus"), "bus.next")
        self.assertIsNone(am.status_widget(ws, "Spotify"))

    def test_line(self):
        self.assertEqual(am.status_line({"value": "61C in 6 min", "tone": "good"}), ("61C in 6 min", "good"))
        self.assertIsNone(am.status_line({"value": "--"}))
        self.assertIsNone(am.status_line(None))
        self.assertTrue(am.status_line({"value": "x" * 40})[0].endswith("..."))


if __name__ == "__main__":
    unittest.main()
