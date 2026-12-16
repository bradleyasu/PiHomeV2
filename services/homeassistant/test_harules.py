"""venv/bin/python -m unittest services.homeassistant.test_harules"""
import json
import os
import tempfile
import unittest

from services.homeassistant import harules as hr

INK = "sensor.ink_black"


class MatchTest(unittest.TestCase):
    def test_becomes_is_an_edge(self):
        rule = {"entity_id": "light.x", "condition": "becomes", "state": "on"}
        self.assertTrue(hr.matches(rule, "light.x", "on", "off"))
        self.assertFalse(hr.matches(rule, "light.x", "on", "on"))        # attribute-only update
        self.assertFalse(hr.matches(rule, "light.y", "on", "off"))
        self.assertFalse(hr.matches(rule, "light.x", "off", "on"))

    def test_old_rules_without_a_condition(self):
        self.assertTrue(hr.matches({"entity_id": "a", "state": "on"}, "a", "on", "off"))
        self.assertTrue(hr.matches({"entity_id": "a"}, "a", "heat", "eco"))       # any change
        self.assertFalse(hr.matches({"entity_id": "a"}, "a", "unavailable", "eco"))

    def test_below_fires_when_it_crosses_not_only_at_the_value(self):
        rule = {"entity_id": INK, "condition": "below", "limit": 20}
        self.assertTrue(hr.matches(rule, INK, "19", "21"))     # "becomes 20" would miss this
        self.assertTrue(hr.matches(rule, INK, "19", "20"))
        self.assertFalse(hr.matches(rule, INK, "18", "19"))    # already below: once only
        self.assertFalse(hr.matches(rule, INK, "20", "21"))
        self.assertFalse(hr.matches(rule, INK, "unknown", "21"))

    def test_above(self):
        rule = {"entity_id": "sensor.t", "condition": "above", "limit": 75.5}
        self.assertTrue(hr.matches(rule, "sensor.t", "76", "75"))
        self.assertFalse(hr.matches(rule, "sensor.t", "77", "76"))
        self.assertFalse(hr.matches(rule, "sensor.t", "hot", "75"))

    def test_describe(self):
        states = {INK: {"attributes": {"friendly_name": "Black ink"}}}
        self.assertEqual(hr.describe({"entity_id": INK, "condition": "below", "limit": 20.0}, states),
                         "Black ink goes below 20")
        self.assertEqual(hr.describe({"entity_id": INK, "state": "low"}, states), "Black ink becomes low")
        self.assertEqual(hr.describe({"entity_id": "x.y"}, {}), "x.y changes")

    def test_validate(self):
        r = {"entity_id": INK, "action": {"type": "toast"}, "condition": "below", "limit": "20"}
        self.assertIsNone(hr.validate(r))
        self.assertEqual(r["event"], {"type": "toast"})
        self.assertEqual(r["limit"], 20.0)
        self.assertNotIn("action", r)
        self.assertIsNotNone(hr.validate({"entity_id": INK, "condition": "above", "limit": "lots"}))
        self.assertIsNotNone(hr.validate({"entity_id": "", "condition": "changes"}))


class MigrateTest(unittest.TestCase):
    def test_moves_old_listeners_once(self):
        d = tempfile.mkdtemp()
        legacy = os.path.join(d, "ha_listeners.pihome")
        json.dump([{"id": "a1", "entity_id": "light.x", "state": "on", "action": {"type": "toast"}},
                   {"id": "b2", "entity_id": "sensor.y", "state": None, "action": {"type": "sfx"}}],
                  open(legacy, "w"))
        store = hr.make_store(os.path.join(d, "rules.json"), legacy, register=False)
        rules = {r["id"]: r for r in store.list()["body"]["rules"]}
        self.assertEqual(rules["a1"]["condition"], "becomes")
        self.assertEqual(rules["a1"]["event"], {"type": "toast"})
        self.assertEqual(rules["b2"]["condition"], "changes")
        self.assertTrue(rules["a1"]["enabled"])
        self.assertFalse(os.path.exists(legacy))
        self.assertTrue(os.path.exists(legacy + ".migrated"))
        again = hr.make_store(os.path.join(d, "rules.json"), legacy, register=False)
        self.assertEqual(len(again.list()["body"]["rules"]), 2)


if __name__ == "__main__":
    unittest.main()
