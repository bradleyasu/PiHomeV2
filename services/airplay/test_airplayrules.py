"""venv/bin/python -m unittest services.airplay.test_airplayrules"""
import json
import os
import tempfile
import unittest

from services.airplay import airplayrules as ar


class AirPlayRulesTest(unittest.TestCase):
    def test_migrate_and_validate(self):
        d = tempfile.mkdtemp()
        legacy = os.path.join(d, "airplay_listeners.pihome")
        json.dump([{"id": "s", "trigger": "on_start", "action": {"type": "lifx", "action": "on"}},
                   {"id": "bad", "trigger": "sometimes", "action": {"type": "sfx"}}], open(legacy, "w"))
        store = ar.make_store(os.path.join(d, "r.json"), legacy, register=False)
        rules = store.list()["body"]["rules"]
        self.assertEqual([r["id"] for r in rules], ["s"])
        self.assertEqual(rules[0]["event"]["type"], "lifx")
        self.assertEqual(ar.describe(rules[0]), "AirPlay starts playing")
        self.assertTrue(os.path.exists(legacy + ".migrated"))

    def test_old_action_name_is_accepted(self):
        r = {"trigger": "on_stop", "action": {"type": "sfx"}}
        self.assertIsNone(ar.validate(r))
        self.assertEqual(r["event"], {"type": "sfx"})


if __name__ == "__main__":
    unittest.main()
