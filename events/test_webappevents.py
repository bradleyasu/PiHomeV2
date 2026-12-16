"""Tests for the web app events' pure parts. Run: venv/bin/python -m unittest events.test_webappevents"""
import unittest

from composites.AppMenu.appmodel import AppEntry
from events.webappevents import setting_card, widget_card
from screens.Settings.settingsmodel import Setting
from util.homewidgets import WidgetEntry


class WidgetCardTest(unittest.TestCase):
    def test_card_carries_app_glyph_and_tint(self):
        entry = WidgetEntry("bambu.print", "Print", "progress", None, screen_dir="BambuLab", size="chip")
        app = AppEntry("_bambulab", "BambuLab", "BambuLab", glyph="print", category="devices")
        card = widget_card(entry, "ok", {"key": "PRINT", "percent": (42,)}, app)
        self.assertEqual(card["app"], "_bambulab")
        self.assertEqual(card["glyph"], "print")
        self.assertEqual(card["hue"], "#9FD0F0")
        self.assertEqual(card["payload"]["percent"], [42])   # tuples become lists

    def test_card_without_an_app(self):
        entry = WidgetEntry("x.y", "X", "stat", None, screen_dir="Gone")
        card = widget_card(entry, "offline", None)
        self.assertIsNone(card["app"])
        self.assertEqual(card["category"], "more")
        self.assertIsNone(card["payload"])


class SettingCardTest(unittest.TestCase):
    def test_secret_value_never_sent(self):
        s = Setting({"type": "string", "title": "API key", "section": "pihole", "key": "api_key"})
        card = setting_card(s, "hunter2-secret")
        self.assertEqual(card["value"], "")
        self.assertTrue(card["is_set"])
        self.assertTrue(card["secret"])
        self.assertNotIn("hunter2", card["display"])

    def test_plain_value_sent(self):
        s = Setting({"type": "numeric", "title": "Refresh", "section": "x", "key": "refresh"})
        card = setting_card(s, "60")
        self.assertEqual(card["value"], "60")
        self.assertEqual(card["keypad"], "number")

    def test_empty_secret_is_not_set(self):
        s = Setting({"type": "string", "title": "Token", "section": "x", "key": "token"})
        self.assertFalse(setting_card(s, "")["is_set"])


class RuleKeyTest(unittest.TestCase):
    def test_rule_without_id_uses_the_store_key(self):
        from events.webappevents import rule_key

        class Store:
            _key_fn = staticmethod(lambda r: f"{r.get('device') or '*'}|{r.get('command')}")
        self.assertEqual(rule_key(Store(), {"command": "lid_open"}), "*|lid_open")
        self.assertEqual(rule_key(Store(), {"id": "abc", "command": "x"}), "abc")


if __name__ == "__main__":
    unittest.main()
