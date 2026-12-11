"""Headless tests for the picker's card logic and the strip's drop-slot maths.

Run:  venv/bin/python -m unittest composites.WidgetPicker.test_widgetpicker
(imports Kivy widget modules but opens no window)
"""

import unittest

from composites.ContextStrip.contextstrip import drop_index, shown_ids
from composites.WidgetPicker.widgetpicker import picker_cards
from util.homewidgets import STATUS_NEEDS_SETUP, STATUS_OK


class E:
    def __init__(self, id, screen):
        self.id, self.label, self.screen_dir, self.screen_label = id, id.title(), screen, screen


ENTRIES = [E("cal", "Calendar"), E("print", "Bambu Lab"), E("power", "Emporia"), E("hole", "Pi-hole")]
STATUS = {"cal": STATUS_OK, "print": STATUS_OK, "power": STATUS_OK, "hole": STATUS_NEEDS_SETUP}


class TestPickerCards(unittest.TestCase):
    def test_add_states(self):
        cards = picker_cards(ENTRIES, ["cal"], STATUS)
        self.assertEqual([(c["id"], c["state"], c["pickable"]) for c in cards],
                         [("cal", "placed", False), ("print", "add", True),
                          ("power", "add", True), ("hole", "setup", True)])
        self.assertEqual(cards[1]["screen"], "Bambu Lab")

    def test_replace_hides_the_chip_being_swapped(self):
        cards = picker_cards(ENTRIES, ["cal", "print"], STATUS, replace="print")
        self.assertEqual([(c["id"], c["state"]) for c in cards],
                         [("cal", "placed"), ("power", "replace"), ("hole", "setup")])


class TestShownIds(unittest.TestCase):
    def test_media_takes_two_slots(self):
        self.assertEqual(shown_ids(["a", "b", "c", "d"], media=True, editing=False), ["a", "b"])
        self.assertEqual(shown_ids(["a"], media=True, editing=False), ["a"])

    def test_no_media_or_editing_shows_all(self):
        self.assertEqual(shown_ids(["a", "b", "c", "d"], media=False, editing=False), ["a", "b", "c", "d"])
        self.assertEqual(shown_ids(["a", "b", "c", "d"], media=True, editing=True), ["a", "b", "c", "d"])


class TestDropIndex(unittest.TestCase):
    def test_nearest_slot(self):
        centers = [100, 300, 500]
        self.assertEqual(drop_index(centers, 90), 0)
        self.assertEqual(drop_index(centers, 390), 1)
        self.assertEqual(drop_index(centers, 900), 2)
        self.assertEqual(drop_index([], 50), 0)


if __name__ == "__main__":
    unittest.main()
