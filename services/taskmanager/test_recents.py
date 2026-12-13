"""Headless tests: venv/bin/python -m unittest services.taskmanager.test_recents"""
import os
import sys
import tempfile
import unittest
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from services.taskmanager import recents as r  # noqa: E402

NOW = datetime(2026, 12, 13, 10, 0)


def e(name, t="09:00"):
    return r.entry_for(name, "", 2, 0, datetime(2026, 12, 13, *map(int, t.split(":"))))


class Recents(unittest.TestCase):
    def test_matches_prefix_then_word(self):
        es = [e("Take out the trash"), e("Water the plants"), e("Trash day reminder")]
        self.assertEqual([x["name"] for x in r.matches(es, "tr")], ["Trash day reminder", "Take out the trash"])
        self.assertEqual([x["name"] for x in r.matches(es, "take out")], ["Take out the trash"])
        self.assertEqual(len(r.matches(es, "")), 3)

    def test_merge_dedupes_by_name_newest_first_and_caps(self):
        es = [e("A"), e("B")]
        es = r.merge(es, e("  b "))
        self.assertEqual([x["name"] for x in es], ["b", "A"])
        for i in range(30):
            es = r.merge(es, e("T%d" % i))
        self.assertEqual(len(es), r.MAX)

    def test_next_at(self):
        self.assertEqual(r.next_at("20:00", NOW), datetime(2026, 12, 13, 20, 0))
        self.assertEqual(r.next_at("09:00", NOW), datetime(2026, 12, 14, 9, 0))

    def test_store_round_trip_and_extra(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "sub", "recents.json")
            s = r.TaskRecents(p)
            s.record(e("Fiber!"), last={"when": 3})
            s2 = r.TaskRecents(p)
            self.assertEqual([x["name"] for x in s2.tasks()], ["Fiber!"])
            self.assertEqual(s2.last(), {"when": 3})
            names = [x["name"] for x in s2.tasks(extra=[e("fiber!"), e("Poppy Prozac")])]
            self.assertEqual(names, ["Fiber!", "Poppy Prozac"])

    def test_bad_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "recents.json")
            open(p, "w").write("{nope")
            self.assertEqual(r.TaskRecents(p).tasks(), [])


if __name__ == "__main__":
    unittest.main()
