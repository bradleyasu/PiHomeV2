import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from composites.Notifications import notifview as nv  # noqa: E402


def note(i, **kw):
    d = {"id": "n%d" % i, "title": "T%d" % i, "ts": 1000 + i}
    d.update(kw)
    return d


class TestNotifView(unittest.TestCase):
    def test_rel_time(self):
        self.assertEqual(nv.rel_time(1000, now=1030), "now")
        self.assertEqual(nv.rel_time(1000, now=1000 + 5 * 60), "5m")
        self.assertEqual(nv.rel_time(1000, now=1000 + 3 * 3600), "3h")
        self.assertEqual(nv.rel_time(1000, now=1000 + 2 * 86400), "2d")
        self.assertEqual(nv.rel_time(None), "")
        self.assertEqual(nv.rel_time(2000, now=1000), "now")   # clock skew

    def test_action_label(self):
        self.assertEqual(nv.action_label(note(1)), "")
        self.assertEqual(nv.action_label(note(1, event={"type": "app"})), "Open")
        self.assertEqual(nv.action_label(note(1, event={"type": "x"}, action="Lock it")), "Lock it")
        self.assertEqual(nv.action_label(note(1, action="Lock it")), "")   # no event, no button

    def test_glyph_and_level(self):
        self.assertEqual(nv.level_of(note(1, level="bogus")), "info")
        self.assertEqual(nv.glyph_of(note(1, level="success")), "")

    def test_stack_view_default_front_is_newest(self):
        notes = [note(i) for i in range(1, 6)]
        front, rows, more = nv.stack_view(notes)
        self.assertEqual(front["id"], "n5")
        self.assertEqual([r["id"] for r in rows], ["n4", "n3", "n2"])
        self.assertEqual(more, 1)

    def test_stack_view_selected_front(self):
        notes = [note(i) for i in range(1, 4)]
        front, rows, more = nv.stack_view(notes, "n2")
        self.assertEqual(front["id"], "n2")
        self.assertEqual([r["id"] for r in rows], ["n3", "n1"])
        self.assertEqual(more, 0)

    def test_stack_view_unknown_front_and_empty(self):
        self.assertEqual(nv.stack_view([note(1)], "gone")[0]["id"], "n1")
        self.assertEqual(nv.stack_view([]), (None, [], 0))

    def test_step_front_wraps(self):
        notes = [note(i) for i in range(1, 4)]     # newest first: n3, n2, n1
        self.assertEqual(nv.step_front(notes, "n3", 1), "n2")
        self.assertEqual(nv.step_front(notes, "n1", 1), "n3")
        self.assertEqual(nv.step_front(notes, "n3", -1), "n1")
        self.assertIsNone(nv.step_front([], None, 1))

    def test_more_label(self):
        self.assertEqual(nv.more_label(0), "")
        self.assertEqual(nv.more_label(2), "+2 more")

    def test_list_view_newest_open(self):
        notes = [note(i) for i in range(1, 6)]
        items, hidden = nv.list_view(notes)
        self.assertEqual([n["id"] for n, _ in items], ["n5", "n4", "n3"])
        self.assertEqual([o for _, o in items], [True, False, False])
        self.assertEqual(hidden, 2)

    def test_list_view_selected_stays_in_place(self):
        notes = [note(i) for i in range(1, 6)]
        items, hidden = nv.list_view(notes, "n4")
        self.assertEqual([n["id"] for n, o in items if o], ["n4"])
        self.assertEqual(items[0][0]["id"], "n5")

    def test_list_view_past_the_fold_shows_all(self):
        notes = [note(i) for i in range(1, 6)]
        items, hidden = nv.list_view(notes, "n1")
        self.assertEqual(len(items), 5)
        self.assertEqual(hidden, 0)
        self.assertTrue(items[-1][1])

    def test_list_view_show_all_and_empty(self):
        notes = [note(i) for i in range(1, 6)]
        self.assertEqual(nv.list_view(notes, show_all=True)[1], 0)
        self.assertEqual(nv.list_view([]), ([], 0))

    def test_earlier_and_kicker(self):
        self.assertEqual(nv.earlier_label(0), "")
        self.assertEqual(nv.earlier_label(5), "Show 5 earlier")
        self.assertEqual(nv.kicker_of(note(1, source="Bambu Lab")), "BAMBU LAB")
        self.assertEqual(nv.kicker_of(note(1)), "")


if __name__ == "__main__":
    unittest.main()
