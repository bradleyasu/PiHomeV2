"""Hex, without Kivy: the game, its save file, this month's score, and what the
Home chip and panel show. Tests in screens/HexGame/tests/.

Blue joins the left and right edges, Red the top and bottom. Cells are (row,
col) on an n x n rhombus; each row is shifted half a cell right of the one
above, so a cell's neighbours are the six in DIRS.

One store (``HEX``) is shared by the screen, the Home widgets and the
automation trigger: it keeps the game in ``cache/hexgame_state.json`` and the
wins in ``cache/hexgame_scores.json``, and tells listeners when either changes.
"""

import json
import os
import threading
import time
from collections import deque

EMPTY, BLUE, RED = 0, 1, 2
DIRS = ((-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0))
SIZES = (7, 9, 11)
LEVELS = ("easy", "medium", "hard")
LEVEL_NAMES = {"easy": "Easy", "medium": "Medium", "hard": "Hard"}
COLORS = {BLUE: "#6FA3E0", RED: "#E06A4E"}
COLOR_NAMES = {BLUE: "Blue", RED: "Red"}
SIDES = {BLUE: "Left to right", RED: "Top to bottom"}
PERSON, PIHOME = "person", "pihome"
PIHOME_NAME = "PiHome"

STATE_FILE = "cache/hexgame_state.json"
SCORE_FILE = "cache/hexgame_scores.json"
OLD_FILE = "screens/HexGame/game_state.json"      # before 2026-12: inside the app


def other(player):
    return RED if player == BLUE else BLUE


def neighbours(r, c, n):
    for dr, dc in DIRS:
        rr, cc = r + dr, c + dc
        if 0 <= rr < n and 0 <= cc < n:
            yield rr, cc


def _starts(player, n):
    return [(r, 0) for r in range(n)] if player == BLUE else [(0, c) for c in range(n)]


def _is_end(player, r, c, n):
    return c == n - 1 if player == BLUE else r == n - 1


def win_path(board, player):
    """The fewest of ``player``'s stones joining their two edges, start to end,
    or None when they aren't joined."""
    n = len(board)
    prev = {}
    q = deque()
    for cell in _starts(player, n):
        if board[cell[0]][cell[1]] == player:
            prev[cell] = None
            q.append(cell)
    while q:
        r, c = q.popleft()
        if _is_end(player, r, c, n):
            path = [(r, c)]
            while prev[path[-1]] is not None:
                path.append(prev[path[-1]])
            return path[::-1]
        for nb in neighbours(r, c, n):
            if nb not in prev and board[nb[0]][nb[1]] == player:
                prev[nb] = (r, c)
                q.append(nb)
    return None


# ── The game ────────────────────────────────────────────────────────────────

class Game:
    """One game. ``players``: {BLUE: {"name", "kind"}, RED: {...}}; kind is
    PERSON or PIHOME. Blue moves first."""

    def __init__(self, size=7, players=None, level="medium"):
        self.size = size if size in SIZES else 7
        self.board = [[EMPTY] * self.size for _ in range(self.size)]
        self.history = []                 # [(r, c, player)]
        self.players = players or {BLUE: {"name": "Player 1", "kind": PERSON},
                                   RED: {"name": "Player 2", "kind": PERSON}}
        self.level = level if level in LEVELS else "medium"
        self.winner = None
        self.path = []
        self.started = time.time()
        self.ended = None
        self.id = "%x" % int(self.started * 1000)

    @property
    def turn(self):
        return BLUE if len(self.history) % 2 == 0 else RED

    @property
    def over(self):
        return self.winner is not None

    @property
    def move(self):
        """The number of the move about to be played (1 before the first)."""
        return len(self.history) + 1

    def name(self, player):
        return self.players[player]["name"]

    def kind(self, player):
        return self.players[player].get("kind", PERSON)

    def against_pihome(self):
        return PIHOME in (self.kind(BLUE), self.kind(RED))

    def pihome_to_play(self):
        return not self.over and self.kind(self.turn) == PIHOME

    def stones(self, player):
        return sum(1 for _r, _c, p in self.history if p == player) if self.history else \
            sum(v == player for row in self.board for v in row)

    def empty(self, r, c):
        return 0 <= r < self.size and 0 <= c < self.size and self.board[r][c] == EMPTY

    def place(self, r, c):
        """Play the current player's stone. True if it was played."""
        if self.over or not self.empty(r, c):
            return False
        player = self.turn
        self.board[r][c] = player
        self.history.append((r, c, player))
        path = win_path(self.board, player)
        if path:
            self.winner, self.path, self.ended = player, path, time.time()
        return True

    def can_undo(self):
        if self.over or not self.history:
            return False
        if self.against_pihome():
            # Back to the person's last move: there must be one.
            return any(self.kind(p) == PERSON for _r, _c, p in self.history)
        return True

    def undo(self):
        """Take back the last move; against PiHome, its reply and your move."""
        if not self.can_undo():
            return False
        while self.history:
            r, c, p = self.history.pop()
            self.board[r][c] = EMPTY
            if self.kind(p) == PERSON:
                break
        return True

    def last(self):
        return self.history[-1][:2] if self.history else None

    def minutes(self):
        end = self.ended or time.time()
        return max(1, int(round((end - self.started) / 60.0)))

    def loser(self):
        return other(self.winner) if self.winner else None

    def to_dict(self):
        return {"v": 2, "id": self.id, "size": self.size, "board": self.board,
                "history": [list(h) for h in self.history],
                "players": {str(k): v for k, v in self.players.items()}, "level": self.level,
                "winner": self.winner, "path": [list(p) for p in self.path],
                "started": self.started, "ended": self.ended}

    @classmethod
    def from_dict(cls, d):
        g = cls(int(d.get("size", 7)))
        g.board = [[int(v) for v in row] for row in d.get("board") or g.board]
        if len(g.board) != g.size or any(len(row) != g.size for row in g.board):
            raise ValueError("board size")
        g.history = [tuple(int(x) for x in h) for h in d.get("history") or []]
        if d.get("players"):
            g.players = {int(k): dict(v) for k, v in d["players"].items()}
        g.level = d.get("level") if d.get("level") in LEVELS else "medium"
        g.winner = d.get("winner")
        g.path = [tuple(p) for p in d.get("path") or []]
        g.started = float(d.get("started") or time.time())
        g.ended = d.get("ended")
        g.id = d.get("id") or g.id
        return g

    @classmethod
    def from_old(cls, d):
        """The save file from before the redesign (no move list: no undo)."""
        g = cls(int(d.get("size", 7)))
        g.board = [[int(v) for v in row] for row in d["board"]]
        names = d.get("names") or {}
        g.players = {BLUE: {"name": names.get("1") or "Player 1", "kind": PERSON},
                     RED: {"name": names.get("2") or "Player 2", "kind": PERSON}}
        # Stones in any order: enough for whose turn it is and the counts.
        blues = [(r, c, BLUE) for r, row in enumerate(g.board) for c, v in enumerate(row) if v == BLUE]
        reds = [(r, c, RED) for r, row in enumerate(g.board) for c, v in enumerate(row) if v == RED]
        g.history = [m for pair in zip(blues, reds) for m in pair] + blues[len(reds):] + reds[len(blues):]
        for p in (BLUE, RED):
            path = win_path(g.board, p)
            if path:
                g.winner, g.path, g.ended = p, path, time.time()
        if d.get("phase") == "welcome" and not g.history:
            return None
        return g


def game_minutes_text(g):
    return "%d move%s, %d min" % (len(g.history), "" if len(g.history) == 1 else "s", g.minutes())


# ── Score ───────────────────────────────────────────────────────────────────

def month_key(t=None):
    return time.strftime("%Y-%m", time.localtime(t if t is not None else time.time()))


def pair_key(a, b):
    return "|".join(sorted([a.strip().casefold(), b.strip().casefold()]))


def add_win(scores, winner, loser, t=None):
    """``scores`` updated in place: one more win for ``winner`` against ``loser``."""
    month = scores.setdefault(month_key(t), {})
    pair = month.setdefault(pair_key(winner, loser), {})
    k = winner.strip().casefold()
    pair[k] = int(pair.get(k, 0)) + 1
    # Keep a year of months.
    for old in sorted(scores)[:-12]:
        scores.pop(old, None)
    return scores


def score(scores, a, b, t=None):
    """(wins for a, wins for b) this month."""
    pair = (scores.get(month_key(t)) or {}).get(pair_key(a, b)) or {}
    return int(pair.get(a.strip().casefold(), 0)), int(pair.get(b.strip().casefold(), 0))


# ── Home payloads ───────────────────────────────────────────────────────────

def _lead(name, player):
    return {"text": (name or "?")[:4].upper(), "color": COLORS[player]}


def _score_text(g, sc):
    a, b = sc
    return "%s %d, %s %d this month" % (g.name(BLUE), a, g.name(RED), b)


def chip(g, sc, thinking=False):
    """The stat chip: whose turn it is, or the score between games."""
    if g is None:
        return {"key": "HEX", "value": "New game", "unit": "tap to play", "empty": "No game yet"}
    rows = [{"lead": _lead(g.name(p), p), "label": COLOR_NAMES[p] + (", to play" if not g.over and g.turn == p else ""),
             "value": "%d stones" % g.stones(p)} for p in (BLUE, RED)]
    rows.append({"label": "Board", "value": "%dx%d, move %d" % (g.size, g.size, len(g.history))})
    if g.against_pihome():
        rows.append({"label": "PiHome plays", "value": LEVEL_NAMES[g.level]})
    rows.append({"label": "This month", "value": "%s %d, %s %d" % (g.name(BLUE), sc[0], g.name(RED), sc[1])})
    if g.over:
        return {"key": "HEX", "lead": _lead(g.name(g.winner), g.winner), "value": "won",
                "unit": "%d - %d this month" % (sc[0], sc[1]) if g.winner == BLUE else "%d - %d this month" % (sc[1], sc[0]),
                "tone": "default", "rows": rows}
    p = g.turn
    return {"key": "HEX", "lead": _lead(g.name(p), p), "value": "thinking" if thinking else "to play",
            "unit": "move %d" % g.move, "tone": "accent", "rows": rows}


def board_map(g):
    """The board as a panel map: its four coloured edges as lines, a dot per cell."""
    n = g.size
    h = 0.866

    def xy(r, c):
        return [round(c + r * 0.5, 3), round(-r * h, 3)]
    o = 0.75
    top = [[-0.5, o * h], [n - 0.5, o * h]]
    bottom = [[(n - 1) * 0.5 - 0.5, -(n - 1) * h - o * h], [(n - 1) * 0.5 + n - 0.5, -(n - 1) * h - o * h]]
    left = [[-0.5 - o, 0], [(n - 1) * 0.5 - 0.5 - o, -(n - 1) * h]]
    right = [[n - 0.5 + o, 0], [(n - 1) * 0.5 + n - 0.5 + o, -(n - 1) * h]]
    lines = [{"points": top, "color": COLORS[RED]}, {"points": bottom, "color": COLORS[RED]},
             {"points": left, "color": COLORS[BLUE]}, {"points": right, "color": COLORS[BLUE]}]
    last = g.last()
    path = set(map(tuple, g.path))
    marks = []
    for r in range(n):
        for c in range(n):
            v = g.board[r][c]
            m = {"at": xy(r, c), "kind": "dot"}
            if v:
                m["color"] = COLORS[v]
                if g.over and (r, c) not in path:
                    m["dim"] = True
                if (r, c) == last and not g.over:
                    m["label"] = "*"
            else:
                m["dim"] = True
            marks.append(m)
    return {"lines": lines, "marks": marks}


def panel(g, sc, thinking=False):
    """The panel: the board itself, small. Hidden when no game is going."""
    if g is None or g.over:
        return {"key": "HEX", "title": "No game going", "hide": True}
    p = g.turn
    who = "Thinking" if thinking else ("%s to play" % g.name(p))[:12]
    sub = ("Against PiHome, %s" % LEVEL_NAMES[g.level]) if g.against_pihome() else _score_text(g, sc)
    return {"key": "HEX", "badge": {"text": who, "tone": "accent"}, "map": board_map(g),
            "title": "Move %d on %dx%d" % (g.move, g.size, g.size), "subtitle": sub}


SAMPLE_MOVES = [(3, 3), (2, 3), (2, 2), (1, 4), (4, 2), (4, 3), (2, 1), (3, 4), (4, 4)]


def sample_game():
    """A game in progress for widget previews."""
    g = Game(7, {BLUE: {"name": "Brad", "kind": PERSON}, RED: {"name": "Alex", "kind": PERSON}})
    for r, c in SAMPLE_MOVES:
        g.place(r, c)
    return g


# ── The store ───────────────────────────────────────────────────────────────

class HexStore:
    """The current game and the scores, on disk, with change listeners."""

    def __init__(self, state_file=STATE_FILE, score_file=SCORE_FILE, old_file=OLD_FILE):
        self._state_file, self._score_file, self._old_file = state_file, score_file, old_file
        self._lock = threading.RLock()
        self._listeners = []
        self.game = None
        self.scores = {}
        self.thinking = False
        self.last_setup = {}
        self._loaded = False

    def load(self):
        with self._lock:
            if self._loaded:
                return self
            self._loaded = True
            try:
                with open(self._state_file) as f:
                    d = json.load(f)
                self.last_setup = d.get("setup") or {}
                self.game = Game.from_dict(d["game"]) if d.get("game") else None
            except FileNotFoundError:
                self._migrate()
            except Exception:
                self.game = None
            try:
                with open(self._score_file) as f:
                    self.scores = json.load(f) or {}
            except Exception:
                self.scores = {}
        return self

    def _migrate(self):
        try:
            with open(self._old_file) as f:
                old = json.load(f)
            self.game = Game.from_old(old)
            self.save()
            os.remove(self._old_file)
        except Exception:
            self.game = None

    def save(self):
        with self._lock:
            data = {"setup": self.last_setup, "game": self.game.to_dict() if self.game else None}
            _write(self._state_file, data)

    def _save_scores(self):
        _write(self._score_file, self.scores)

    # listeners: fn() on any change, from any thread
    def add_listener(self, fn):
        if fn not in self._listeners:
            self._listeners.append(fn)

    def remove_listener(self, fn):
        if fn in self._listeners:
            self._listeners.remove(fn)

    def changed(self):
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:
                pass

    def score(self, g=None):
        g = g or self.game
        if g is None:
            return 0, 0
        return score(self.scores, g.name(BLUE), g.name(RED))

    def new_game(self, size, players, level):
        with self._lock:
            self.game = Game(size, players, level)
            self.last_setup = {"size": size, "level": level,
                               "players": {str(k): v for k, v in players.items()}}
            self.thinking = False
            self.save()
        self.changed()
        return self.game

    def play(self, r, c, game_id=None):
        """Place a stone in the current game. Returns True if played; when it
        wins, the score is kept and the automations fire (via on_win)."""
        with self._lock:
            g = self.game
            if g is None or (game_id and g.id != game_id) or not g.place(r, c):
                return False
            if g.over:
                add_win(self.scores, g.name(g.winner), g.name(g.loser()))
                self._save_scores()
            self.save()
        if g.over and self.on_win:
            try:
                self.on_win(g)
            except Exception:
                pass
        self.changed()
        return True

    on_win = None

    def undo(self):
        with self._lock:
            ok = self.game is not None and self.game.undo()
            if ok:
                self.save()
        if ok:
            self.changed()
        return ok

    def set_thinking(self, on):
        if self.thinking != on:
            self.thinking = on
            self.changed()


def _write(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


HEX = HexStore()
