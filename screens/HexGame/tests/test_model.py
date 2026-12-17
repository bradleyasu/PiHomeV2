"""Hex model, computer player and automation tests. Run:
venv/bin/python -m unittest screens.HexGame.tests.test_model"""

import json
import os
import random
import tempfile
import time
import unittest

from screens.HexGame import hexai, hexmodel as hm
from screens.HexGame.hexmodel import BLUE, RED, PERSON, PIHOME


def people(a="Brad", b="Alex"):
    return {BLUE: {"name": a, "kind": PERSON}, RED: {"name": b, "kind": PERSON}}


class GameTest(unittest.TestCase):
    def test_turns_win_and_path(self):
        g = hm.Game(7, people())
        self.assertEqual(g.turn, BLUE)
        # Blue across row 3, Red wasting moves in row 0.
        for c in range(7):
            self.assertTrue(g.place(3, c))
            if c < 6:
                self.assertTrue(g.place(0, c))
        self.assertEqual(g.winner, BLUE)
        self.assertEqual(g.path, [(3, c) for c in range(7)])
        self.assertFalse(g.place(5, 5))           # over
        self.assertFalse(g.can_undo())

    def test_red_top_to_bottom_uses_hex_neighbours(self):
        b = [[0] * 3 for _ in range(3)]
        b[0][2], b[1][1], b[2][0] = RED, RED, RED   # a diagonal is joined in hex
        self.assertEqual(hm.win_path(b, RED), [(0, 2), (1, 1), (2, 0)])
        b2 = [[0] * 3 for _ in range(3)]
        b2[0][0], b2[1][1], b2[2][2] = RED, RED, RED  # the other diagonal isn't
        self.assertIsNone(hm.win_path(b2, RED))

    def test_taken_and_undo(self):
        g = hm.Game(7, people())
        g.place(3, 3)
        self.assertFalse(g.place(3, 3))
        g.place(2, 2)
        self.assertTrue(g.undo())
        self.assertEqual((g.turn, g.board[2][2], len(g.history)), (RED, 0, 1))

    def test_undo_against_pihome_takes_both(self):
        g = hm.Game(7, {BLUE: {"name": "Brad", "kind": PERSON}, RED: {"name": "PiHome", "kind": PIHOME}})
        g.place(3, 3); g.place(2, 4)
        self.assertTrue(g.undo())
        self.assertEqual(g.history, [])
        pi_first = hm.Game(7, {BLUE: {"name": "PiHome", "kind": PIHOME}, RED: {"name": "Brad", "kind": PERSON}})
        pi_first.place(3, 3)
        self.assertFalse(pi_first.can_undo())       # nothing of yours to take back
        pi_first.place(2, 2); pi_first.place(4, 4)
        pi_first.undo()
        self.assertEqual(len(pi_first.history), 1)

    def test_round_trip_and_old_file(self):
        g = hm.Game(9, people(), "hard")
        g.place(4, 4); g.place(3, 5)
        g2 = hm.Game.from_dict(json.loads(json.dumps(g.to_dict())))
        self.assertEqual((g2.size, g2.board, g2.history, g2.level, g2.name(RED)),
                         (9, g.board, g.history, "hard", "Alex"))
        board = [[0] * 7 for _ in range(7)]
        board[3][3], board[2][2], board[4][4] = BLUE, RED, BLUE
        old = hm.Game.from_old({"size": 7, "phase": "play", "board": board, "names": {"1": "Brad", "2": "Alex"}})
        self.assertEqual((old.turn, old.stones(BLUE), old.stones(RED), old.name(BLUE)), (RED, 2, 1, "Brad"))
        self.assertIsNone(hm.Game.from_old({"size": 7, "phase": "welcome", "board": [[0] * 7] * 7}))


class StoreTest(unittest.TestCase):
    def test_store_migrates_keeps_score_and_fires(self):
        d = tempfile.mkdtemp()
        old = os.path.join(d, "old.json")
        board = [[0] * 7 for _ in range(7)]
        board[3][3] = BLUE
        json.dump({"size": 7, "phase": "play", "board": board, "names": {"1": "Brad", "2": "Alex"}}, open(old, "w"))
        st = hm.HexStore(os.path.join(d, "c", "s.json"), os.path.join(d, "c", "sc.json"), old).load()
        self.assertEqual(st.game.stones(BLUE), 1)
        self.assertFalse(os.path.exists(old))
        won, seen = [], []
        st.on_win = won.append
        st.add_listener(lambda: seen.append(1))
        g = st.new_game(7, people(), "medium")
        for c in range(7):
            st.play(3, c, g.id)
            if c < 6:
                st.play(0, c)
        self.assertEqual(len(won), 1)
        self.assertEqual(st.score(), (1, 0))
        self.assertFalse(st.play(5, 5, "other-game"))
        again = hm.HexStore(os.path.join(d, "c", "s.json"), os.path.join(d, "c", "sc.json"), old).load()
        self.assertEqual((again.game.winner, again.score()), (BLUE, (1, 0)))
        self.assertTrue(seen)

    def test_score_is_per_pair_and_month(self):
        s = {}
        hm.add_win(s, "Brad", "Alex", t=time.mktime((2026, 12, 3, 0, 0, 0, 0, 0, -1)))
        hm.add_win(s, "Alex", "Brad", t=time.mktime((2026, 12, 4, 0, 0, 0, 0, 0, -1)))
        hm.add_win(s, "Alex", "brad", t=time.mktime((2026, 12, 5, 0, 0, 0, 0, 0, -1)))
        dec = time.mktime((2026, 12, 9, 0, 0, 0, 0, 0, -1))
        self.assertEqual(hm.score(s, "Brad", "Alex", dec), (1, 2))
        self.assertEqual(hm.score(s, "Brad", "PiHome", dec), (0, 0))
        self.assertEqual(hm.score(s, "Brad", "Alex", time.mktime((2027, 1, 2, 0, 0, 0, 0, 0, -1))), (0, 0))


class PayloadTest(unittest.TestCase):
    def test_chip_panel_and_map(self):
        from util.homewidgets import chip_content, panel_content, STATUS_OK
        g = hm.sample_game()
        c = hm.chip(g, (4, 2))
        self.assertEqual((c["lead"]["text"], c["value"], c["unit"]), ("ALEX", "to play", "move 10"))
        drawn = chip_content("stat", STATUS_OK, c)
        self.assertEqual(len(drawn["rows"]), 4)
        p = hm.panel(g, (4, 2))
        self.assertEqual((p["badge"]["text"], p["title"]), ("Alex to play", "Move 10 on 7x7"))
        m = panel_content(STATUS_OK, p, "Hex")["map"]
        self.assertEqual((len(m["lines"]), len(m["marks"])), (4, 49))
        self.assertTrue(hm.panel(None, (0, 0))["hide"])
        self.assertEqual(hm.chip(None, (0, 0))["value"], "New game")
        g2 = hm.Game(7, people())
        for col in range(7):
            g2.place(3, col)
            if col < 6:
                g2.place(0, col)
        won = hm.chip(g2, (5, 2))
        self.assertEqual((won["lead"]["text"], won["value"], won["unit"]), ("BRAD", "won", "5 - 2 this month"))
        self.assertTrue(hm.panel(g2, (5, 2))["hide"])


class AITest(unittest.TestCase):
    def test_takes_a_win_and_blocks_one(self):
        b = [[0] * 5 for _ in range(5)]
        for c in range(4):
            b[2][c] = BLUE
        self.assertIn(hexai.choose(b, BLUE, "medium"), [(2, 4), (1, 4)])   # both join
        b[1][4] = RED                              # one way left: Red must block it
        for level in ("medium", "hard"):
            self.assertEqual(hexai.choose(b, RED, level), (2, 4))

    def test_distance(self):
        b = [[0] * 5 for _ in range(5)]
        self.assertEqual(hexai.distance(b, BLUE), 5)
        for r in range(5):
            b[r][1] = RED                          # a red column walls Blue off
        self.assertEqual(hexai.distance(b, BLUE), hexai.BLOCKED)
        self.assertEqual(hexai.distance(b, RED), 0)

    def test_levels_beat_random_and_stay_fast(self):
        for level in ("easy", "medium", "hard"):
            rng = random.Random(1)
            wins = 0
            slowest = 0
            for game in range(4 if level == "hard" else 6):
                g = hm.Game(7, {BLUE: {"name": "R", "kind": PERSON}, RED: {"name": "P", "kind": PIHOME}})
                while not g.over:
                    if g.turn == RED:
                        t = time.monotonic()
                        r, c = hexai.choose(g.board, RED, level, rng)
                        slowest = max(slowest, time.monotonic() - t)
                    else:
                        r, c = rng.choice([(r, c) for r in range(7) for c in range(7) if g.board[r][c] == 0])
                    self.assertTrue(g.place(r, c))
                wins += g.winner == RED
            games = 4 if level == "hard" else 6
            self.assertGreaterEqual(wins, games - 1, level)
            self.assertLess(slowest, hexai.TIME_LIMIT[level] + 0.5, level)


class RulesTest(unittest.TestCase):
    def test_rules(self):
        from screens.HexGame import hexrules as hr
        self.assertEqual(hr.describe({"winner": "pihome"}), "PiHome wins a game of Hex")
        self.assertEqual(hr.describe({}), "A game of Hex ends")
        self.assertTrue(hr.wants({"winner": ""}, PIHOME))
        self.assertFalse(hr.wants({"winner": "person"}, PIHOME))
        self.assertIsNotNone(hr.validate({"winner": "x"}))
        g = hm.Game(7, people())
        for col in range(7):
            g.place(3, col)
            if col < 6:
                g.place(0, col)
        self.assertEqual(hr.values(g), {"winner": "Brad", "loser": "Alex", "moves": "13", "size": "7x7",
                                        "minutes": "1"})


if __name__ == "__main__":
    unittest.main()
