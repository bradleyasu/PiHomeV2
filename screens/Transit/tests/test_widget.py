"""Headless tests for the Transit board logic and its Home widget.

Run:  venv/bin/python -m unittest screens.Transit.tests.test_widget
"""

import unittest

from screens.Transit import board
from screens.Transit.budget import shared_guard
from screens.Transit.widgets.departures_widget import (RESERVE, departures_chip,
                                                       should_fetch)
from util.homewidgets import STATUS_OK, chip_content

HOME = (40.0, -80.0)
NOW = 1_800_000_000


def route(name, rid, stop_lat, deps, headsign="Downtown", direction=0):
    items = [{"departure_time": t, "is_real_time": rt} for t, rt in deps]
    return {"global_route_id": rid, "route_short_name": name, "merged_itineraries": [{
        "direction_id": direction,
        "closest_stop": {"stop_lat": stop_lat, "stop_lon": HOME[1], "stop_name": f"Stop {name}"},
        "schedule_items": items,
        "itineraries": [{"headsign": headsign, "schedule_items": []}],
    }]}


class TestBoard(unittest.TestCase):
    def test_groups_merge_duplicates_and_sort_by_distance(self):
        far = route("19", "R19", 40.01, [(NOW + 60, True)])
        near_a = route("54", "R54", 40.001, [(NOW + 240, True)])
        near_b = route("54", "R54", 40.002, [(NOW + 900, False), (NOW + 240, False)])
        groups = board.grouped_directions([far, near_a, near_b], *HOME, NOW)
        self.assertEqual([g["route"]["route_short_name"] for g in groups], ["54", "19"])
        self.assertEqual(groups[0]["departures"],
                         [{"t": NOW + 240, "rt": True}, {"t": NOW + 900, "rt": False}])

    def test_countdown(self):
        deps = [{"t": NOW + 240, "rt": True}, {"t": NOW + 1140, "rt": False}]
        self.assertEqual(board.countdown_text(deps, NOW), "4, 19~ min")
        self.assertEqual(board.countdown_text([], NOW), "--")


class TestDeparturesChip(unittest.TestCase):
    def test_nearest_with_upcoming_departure(self):
        routes = [route("54", "R54", 40.001, [(NOW - 30, True)]),     # nearest, just left
                  route("19", "R19", 40.01, [(NOW + 300, True)], headsign="Oakland")]
        c = departures_chip(routes, *HOME, NOW, fetched_at=NOW - 60)
        self.assertEqual((c["key"], c["value"], c["tone"]), ("19 to Oakland", "5 min", "good"))

    def test_stale_realtime_shown_as_scheduled(self):
        routes = [route("54", "R54", 40.001, [(NOW + 300, True)])]
        c = departures_chip(routes, *HOME, NOW, fetched_at=NOW - 3600)
        self.assertEqual((c["value"], c["tone"]), ("5~ min", "default"))

    def test_headsign_already_has_to(self):
        routes = [route("75", "R75", 40.001, [(NOW + 300, True)], headsign="Outbound to VA Hospital")]
        self.assertEqual(departures_chip(routes, *HOME, NOW, NOW)["key"], "75 Outbound to VA Hospital")

    def test_empty(self):
        self.assertEqual(departures_chip([], *HOME, NOW, None)["value"], "--")
        gone = [route("54", "R54", 40.001, [(NOW - 600, False)])]
        self.assertEqual(departures_chip(gone, *HOME, NOW, NOW)["value"], "No departures soon")

    def test_renders_through_template(self):
        routes = [route("54", "R54", 40.001, [(NOW + 240, True)])]
        c = chip_content("stat", STATUS_OK, departures_chip(routes, *HOME, NOW, NOW))
        self.assertEqual((c["key"], c["value"]), ("54 TO DOWNTOWN", "4 min"))


class TestBudgetGating(unittest.TestCase):
    def test_should_fetch(self):
        self.assertTrue(should_fetch(3600, 60, 1000, hour=12))
        self.assertFalse(should_fetch(3000, 60, 1000, hour=12))       # cache fresh enough
        self.assertFalse(should_fetch(3600, 60, 1000, hour=3))        # quiet hours
        self.assertFalse(should_fetch(3600, 60, RESERVE, hour=12))    # reserve for the screen
        self.assertTrue(should_fetch(1800, 5, 1000, hour=12))         # floor is 30 min
        self.assertFalse(should_fetch(1700, 5, 1000, hour=12))

    def test_shared_guard_is_one_instance(self):
        self.assertIs(shared_guard("cache/test_budget.json"), shared_guard("cache/test_budget.json"))


if __name__ == "__main__":
    unittest.main()
