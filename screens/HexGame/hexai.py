"""PiHome's moves in Hex (Kivy-free; tests in tests/test_ai.py).

It measures each side by how many more stones it still needs to join its
edges (a shortest path where your stones cost 0, empty cells 1 and the other
side's stones can't be crossed). A good move shortens yours and lengthens
theirs.

- easy:   one of the better moves, at random, and sometimes just a nearby one.
- medium: the best move by that measure, looking one move ahead.
- hard:   looks at your best answers to its best moves (two moves ahead),
          within a time limit so a Pi 3 isn't left thinking.
"""

import random
import time
from collections import deque

from screens.HexGame.hexmodel import BLUE, EMPTY, RED, neighbours, other

BLOCKED = 10 ** 6
TIME_LIMIT = {"easy": 1.0, "medium": 2.5, "hard": 6.0}


def distance(board, player):
    """Stones ``player`` still needs to join their edges (0 = joined,
    BLOCKED = can't any more)."""
    n = len(board)
    INF = BLOCKED
    dist = [[INF] * n for _ in range(n)]
    q = deque()
    for i in range(n):
        r, c = (i, 0) if player == BLUE else (0, i)
        v = board[r][c]
        if v == other(player):
            continue
        d = 0 if v == player else 1
        if d < dist[r][c]:
            dist[r][c] = d
            (q.appendleft if d == 0 else q.append)((d, r, c))
    best = INF
    while q:
        d, r, c = q.popleft()
        if d > dist[r][c]:
            continue
        if (c == n - 1) if player == BLUE else (r == n - 1):
            best = min(best, d)
            continue
        for rr, cc in neighbours(r, c, n):
            v = board[rr][cc]
            if v == other(player):
                continue
            nd = d + (0 if v == player else 1)
            if nd < dist[rr][cc]:
                dist[rr][cc] = nd
                (q.appendleft if nd == d else q.append)((nd, rr, cc))
    return best


def _centre_bias(n, r, c):
    # Distance from the middle in hex steps, as a small tie-break.
    m = (n - 1) / 2.0
    dr, dc = r - m, c - m
    return (abs(dr) + abs(dc) + abs(dr + dc)) / 2.0


def candidates(board):
    """Empty cells worth looking at: within two steps of a stone (all cells
    on an empty board)."""
    n = len(board)
    stones = [(r, c) for r in range(n) for c in range(n) if board[r][c] != EMPTY]
    if not stones:
        return [(r, c) for r in range(n) for c in range(n)]
    near = set()
    for r, c in stones:
        for a in neighbours(r, c, n):
            near.add(a)
            for b in neighbours(a[0], a[1], n):
                near.add(b)
    return [p for p in near if board[p[0]][p[1]] == EMPTY]


def score_move(board, player, r, c):
    """How good playing (r, c) is for ``player``: their need minus ours."""
    board[r][c] = player
    mine = distance(board, player)
    theirs = distance(board, other(player))
    board[r][c] = EMPTY
    if mine == 0:
        return BLOCKED                 # it wins
    return (theirs if theirs < BLOCKED else 50) - mine


def ranked(board, player, cells=None, deadline=None):
    n = len(board)
    out = []
    for r, c in cells if cells is not None else candidates(board):
        out.append((score_move(board, player, r, c) - 0.01 * _centre_bias(n, r, c), (r, c)))
        if deadline and time.monotonic() > deadline and len(out) > 4:
            break
    out.sort(key=lambda t: -t[0])
    return out


def choose(board, player, level="medium", rng=None, now=time.monotonic):
    """PiHome's move as (row, col). ``board`` is not changed."""
    rng = rng or random.Random()
    board = [row[:] for row in board]
    n = len(board)
    if all(v == EMPTY for row in board for v in row):
        m = n // 2
        return (m, m) if level != "easy" else rng.choice([(m, m), (m - 1, m + 1), (m + 1, m - 1), (m, m - 1)])
    deadline = now() + TIME_LIMIT.get(level, 2.5)
    first = ranked(board, player, deadline=deadline)
    if not first:
        empties = [(r, c) for r in range(n) for c in range(n) if board[r][c] == EMPTY]
        return rng.choice(empties)
    if first[0][0] >= BLOCKED:
        return first[0][1]                          # take the win
    if level == "easy":
        if rng.random() < 0.3:
            return rng.choice([cell for _s, cell in first[:12]])
        return rng.choice([cell for _s, cell in first[:4]])
    if level == "medium":
        top = [cell for s, cell in first if s >= first[0][0] - 1e-9]
        return rng.choice(top)
    # hard: for each of our best moves, assume their best answer.
    best, best_cell = None, first[0][1]
    for _s, (r, c) in first[:8]:
        if now() > deadline:
            break
        board[r][c] = player
        replies = ranked(board, other(player), deadline=deadline)
        if replies and replies[0][0] >= BLOCKED:
            worst = -BLOCKED                         # it loses next move
        else:
            worst = BLOCKED
            for _rs, (rr, cc) in replies[:6]:
                board[rr][cc] = other(player)
                theirs = distance(board, other(player))
                worst = min(worst, (theirs if theirs < BLOCKED else 50) - distance(board, player))
                board[rr][cc] = EMPTY
                if now() > deadline:
                    break
        board[r][c] = EMPTY
        if best is None or worst > best:
            best, best_cell = worst, (r, c)
    return best_cell
