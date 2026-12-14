"""Headless tests for the picker's card logic and the strip's drop-slot maths.

Run:  venv/bin/python -m unittest composites.WidgetPicker.test_widgetpicker
(imports Kivy widget modules but opens no window)
"""

import unittest

from composites.ContextStrip.contextstrip import drop_index, drop_slot, shown_ids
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

    def test_wide_widget_needs_two_free_slots(self):
        wide = E("bus", "PRT"); wide.units = 2
        cards = picker_cards(ENTRIES[:2] + [wide], ["cal", "print"], STATUS, free=1)
        self.assertEqual([(c["id"], c["state"], c["pickable"]) for c in cards][-1], ("bus", "nofit", False))
        self.assertEqual(cards[-1]["detail"], "PRT - Wide")
        cards = picker_cards([wide], ["cal", "print"], STATUS, free=2)
        self.assertEqual((cards[0]["state"], cards[0]["pickable"]), ("add", True))

    def test_panels_listed_only_for_the_panel_spot(self):
        panel = E("busp", "PRT"); panel.is_panel = True; panel.units = 0
        ids = lambda cards: [c["id"] for c in cards]
        self.assertNotIn("busp", ids(picker_cards(ENTRIES + [panel], [], STATUS)))
        cards = picker_cards(ENTRIES + [panel], [], STATUS, kind="panel")
        self.assertEqual((ids(cards), cards[0]["detail"]), (["busp"], "PRT - Panel"))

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

    def test_drop_slot_mixed_widths(self):
        # others: a wide chip (200) then a chip (90), spacing 10
        self.assertEqual(drop_slot([200, 90], 10, 30), (0, 0))
        self.assertEqual(drop_slot([200, 90], 10, 180), (1, 210))
        self.assertEqual(drop_slot([200, 90], 10, 400), (2, 310))
        self.assertEqual(drop_slot([], 10, 99), (0, 0))

    def test_shown_ids_counts_wide_with_media(self):
        units = {"w": 2}.get
        self.assertEqual(shown_ids(["w", "a"], media=True, editing=False, units=lambda i: units(i, 1)), ["w"])
        self.assertEqual(shown_ids(["a", "w"], media=True, editing=False, units=lambda i: units(i, 1)), ["a"])


if __name__ == "__main__":
    unittest.main()
