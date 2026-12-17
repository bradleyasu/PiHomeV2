"""Hex's widgets: the board, the cards in the rail, and the New game sheet.

The board draws itself from a ``hexmodel.Game``; the rest are built in Python
from ``sheet_colors()`` and rebuilt when the game changes (a few widgets).
"""

import math

from kivy.graphics import Color, Ellipse, Line, Mesh, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.properties import BooleanProperty, NumericProperty, ObjectProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from components.Sheet.kitparts import _line, _text, circle, pill, segmented
from components.Sheet.sheetkit import KitSheet, KitTap, glyph, hex_rgba, paint, with_alpha
from screens.HexGame import hexmodel as hm
from screens.HexGame.hexmodel import BLUE, EMPTY, RED

SQRT3 = math.sqrt(3)
GOLD = [0.94, 0.77, 0.42, 1]
RGBA = {BLUE: hex_rgba(hm.COLORS[BLUE]), RED: hex_rgba(hm.COLORS[RED])}
ONE_TAP_CELL = dp(40)        # cells at least this wide place on the first tap


def _hex(cx, cy, r):
    pts = []
    for a in (-90, -30, 30, 90, 150, 210):
        t = math.radians(a)
        pts.append((cx + r * math.cos(t), cy + r * math.sin(t)))
    return pts


def _fill_hex(cx, cy, r):
    vs = [cx, cy, 0, 0]
    for x, y in _hex(cx, cy, r):
        vs += [x, y, 0, 0]
    x, y = _hex(cx, cy, r)[0]
    vs += [x, y, 0, 0]
    Mesh(vertices=vs, indices=list(range(8)), mode="triangle_fan")


def _ring(cx, cy, r, width):
    pts = [c for p in _hex(cx, cy, r) for c in p]
    Line(points=pts, close=True, width=width, joint="round")


class HexBoardView(Widget):
    """The board. ``on_cell(row, col)`` on a tap; ``cursor`` is (row, col) or None."""

    game = ObjectProperty(None, allownone=True)
    cursor = ObjectProperty(None, allownone=True)
    colors = ObjectProperty(None, allownone=True)
    interactive = BooleanProperty(True)
    cell = NumericProperty(0)          # cell width in px, for the one-tap rule

    def __init__(self, **kw):
        super().__init__(**kw)
        self.on_cell = None
        self.bind(pos=self.redraw, size=self.redraw, game=self.redraw, cursor=self.redraw,
                  colors=self.redraw)

    # geometry
    def _geom(self):
        n = self.game.size
        m = dp(16)
        w_by_width = (self.width - 2 * m) / (1.5 * n - 0.5)
        w_by_height = (self.height - 2 * m) * SQRT3 / (2 + 1.5 * (n - 1))
        W = max(4.0, min(w_by_width, w_by_height))
        R = W / SQRT3
        bw = W * n + (n - 1) * W / 2
        bh = 2 * R + (n - 1) * 1.5 * R
        x0 = self.x + (self.width - bw) / 2
        top = self.top - (self.height - bh) / 2
        return n, W, R, x0, top

    def centre(self, r, c):
        n, W, R, x0, top = self._geom()
        return x0 + W / 2 + c * W + r * W / 2, top - R - r * 1.5 * R

    def cell_at(self, x, y):
        if self.game is None:
            return None
        n, W, R, _x0, _top = self._geom()
        best, best_d = None, None
        for r in range(n):
            for c in range(n):
                cx, cy = self.centre(r, c)
                d = (cx - x) ** 2 + (cy - y) ** 2
                if best_d is None or d < best_d:
                    best, best_d = (r, c), d
        return best if best_d is not None and best_d <= (W * 0.55) ** 2 else None

    def redraw(self, *_):
        self.canvas.clear()
        g, c = self.game, self.colors
        if g is None or c is None or self.width < dp(40):
            return
        n, W, R, x0, top = self._geom()
        self.cell = W
        over = g.over
        path = set(map(tuple, g.path))
        text = c["text"]
        with self.canvas:
            # Edges: Red's top and bottom, Blue's left and right.
            band = dp(2.6)
            side = W * 0.5 + W / 6 + dp(4)
            (tlx, tly), (trx, try_) = self.centre(0, 0), self.centre(0, n - 1)
            (blx, bly), (brx, bry) = self.centre(n - 1, 0), self.centre(n - 1, n - 1)
            a = 0.45 if over else 1
            Color(*with_alpha(RGBA[RED], a))
            Line(points=[tlx - W * 0.35, tly + R + dp(5), trx + W * 0.35, try_ + R + dp(5)], width=band, cap="round")
            Line(points=[blx - W * 0.35, bly - R - dp(5), brx + W * 0.35, bry - R - dp(5)], width=band, cap="round")
            Color(*RGBA[BLUE])
            Line(points=[tlx - side, tly, blx - side, bly], width=band, cap="round")
            Line(points=[trx + side, try_, brx + side, bry], width=band, cap="round")
            for r in range(n):
                for col in range(n):
                    cx, cy = self.centre(r, col)
                    v = g.board[r][col]
                    if v == EMPTY:
                        Color(*with_alpha(text, 0.07 if over else 0.10))
                        _fill_hex(cx, cy, R * 0.93)
                        continue
                    dim = over and (r, col) not in path
                    Color(*with_alpha(RGBA[v], 0.35 if dim else 1))
                    _fill_hex(cx, cy, R * 0.93)
                    Color(1, 1, 1, 0.06 if dim else 0.16)
                    _fill_hex(cx, cy + R * 0.08, R * 0.5)
                    if over and not dim:
                        Color(*GOLD)
                        _ring(cx, cy, R * 0.93, dp(1.6))
            last = g.last()
            if last and not over:
                cx, cy = self.centre(*last)
                Color(1, 1, 1, 0.92)
                d = R * 0.42
                Ellipse(pos=(cx - d / 2, cy - d / 2), size=(d, d))
            if self.cursor and not over:
                cx, cy = self.centre(*self.cursor)
                Color(*with_alpha(RGBA[g.turn], 0.5))
                _fill_hex(cx, cy, R * 0.93)
                Color(*text)
                _ring(cx, cy, R * 1.1, dp(1.8))
                Color(*with_alpha(text, 0.45))
                Line(circle=(cx, cy, R * 1.6), width=dp(1.1))

    def on_touch_down(self, touch):
        if not self.interactive or not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        cell = self.cell_at(*touch.pos)
        if cell is not None and self.on_cell:
            self.on_cell(*cell)
        return True


class MiniBoard(Widget):
    """An empty board drawn small, with its coloured edges (the size tiles)."""

    size_n = NumericProperty(7)
    tint = ObjectProperty([1, 1, 1, 0.3])

    def __init__(self, **kw):
        super().__init__(**kw)
        self.bind(pos=self._draw, size=self._draw, tint=self._draw)

    def _draw(self, *_):
        self.canvas.clear()
        n = int(self.size_n)
        W = min(self.width / (1.5 * n - 0.5 + 1.2), self.height * SQRT3 / (2 + 1.5 * (n - 1)) * 0.86)
        R = W / SQRT3
        bw = W * n + (n - 1) * W / 2
        x0 = self.center_x - bw / 2
        top = self.center_y + (2 * R + (n - 1) * 1.5 * R) / 2

        def ctr(r, c):
            return x0 + W / 2 + c * W + r * W / 2, top - R - r * 1.5 * R
        with self.canvas:
            Color(*self.tint)
            for r in range(n):
                for c in range(n):
                    _fill_hex(*ctr(r, c), R * 0.86)
            (a, b), (c2, d) = ctr(0, 0), ctr(0, n - 1)
            (e, f), (g, h) = ctr(n - 1, 0), ctr(n - 1, n - 1)
            Color(*RGBA[RED])
            Line(points=[a - W * 0.3, b + R + dp(2.5), c2 + W * 0.3, d + R + dp(2.5)], width=dp(1.4))
            Line(points=[e - W * 0.3, f - R - dp(2.5), g + W * 0.3, h - R - dp(2.5)], width=dp(1.4))
            Color(*RGBA[BLUE])
            s = W * 0.7 + dp(2)
            Line(points=[a - s, b, e - s, f], width=dp(1.4))
            Line(points=[c2 + s, d, g + s, h], width=dp(1.4))


class SizeTile(KitTap, BoxLayout):
    """A board size to pick: the board drawn small, its size and how long it takes."""

    selected = BooleanProperty(False)

    def __init__(self, c, n, sub, **kw):
        super().__init__(orientation="vertical", padding=(dp(8), dp(8), dp(8), dp(6)), spacing=dp(2), **kw)
        self._c = c
        with self.canvas.before:
            self._fill = Color(*with_alpha(c["text"], 0.06))
            self._bg = RoundedRectangle(radius=[dp(16)])
        with self.canvas.after:
            self._ring_color = Color(0, 0, 0, 0)
            self._ring = Line(rounded_rectangle=[0, 0, 1, 1, dp(15)], width=dp(1.3))
        self.bind(pos=self._place, size=self._place, selected=self._place)
        self.board = MiniBoard(size_n=n)
        self.add_widget(self.board)
        self.add_widget(_line("%dx%d" % (n, n), c, 15, size_hint_y=None, height=dp(20), halign="center"))
        self.add_widget(_line(sub, c, 12, color="muted", extra=False, size_hint_y=None, height=dp(16),
                              halign="center"))

    def _place(self, *_):
        c = self._c
        self._bg.pos, self._bg.size = self.pos, self.size
        self._ring.rounded_rectangle = [self.x + 1, self.y + 1, self.width - 2, self.height - 2, dp(15)]
        self._ring_color.rgba = c["accent"] if self.selected else (0, 0, 0, 0)
        self._fill.rgba = with_alpha(c["accent"], 0.16) if self.selected else with_alpha(c["text"], 0.06)
        self.board.tint = with_alpha(c["accent"], 0.45) if self.selected else with_alpha(c["text"], 0.22)


def stone(player, size=dp(28)):
    """A player's stone as an icon: a hexagon in their colour."""
    w = Widget(size_hint=(None, None), size=(size, size), pos_hint={"center_y": 0.5})

    def draw(*_):
        w.canvas.clear()
        with w.canvas:
            Color(*RGBA[player])
            _fill_hex(w.center_x, w.center_y, size * 0.5)
            Color(1, 1, 1, 0.18)
            _fill_hex(w.center_x, w.center_y + size * 0.04, size * 0.26)
    w.bind(pos=draw, size=draw)
    draw()
    return w


def _icon(name, color, size):
    return Label(text=glyph(name), font_name="MaterialIcons", font_size=sp(size), color=color,
                 size_hint=(None, None), size=(dp(size + 4), dp(size + 4)))


def card(c, fill=None, padding=(dp(14), dp(12)), spacing=dp(6), radius=dp(20), ring=None, **kw):
    box = BoxLayout(orientation="vertical", padding=padding, spacing=spacing, **kw)
    paint(box, fill or c["card"], radius)
    if ring is not None:
        with box.canvas.after:
            Color(*ring)
            ln = Line(rounded_rectangle=[0, 0, 1, 1, radius], width=dp(1.4))
        box.bind(pos=lambda w, v: setattr(ln, "rounded_rectangle", [w.x + 1, w.y + 1, w.width - 2, w.height - 2, radius - 1]),
                 size=lambda w, v: setattr(ln, "rounded_rectangle", [w.x + 1, w.y + 1, w.width - 2, w.height - 2, radius - 1]))
    return box


def player_card(c, g, player, thinking=False, height=dp(118)):
    """Name, side, stones, and whose turn it is (that card gets a ring)."""
    active = not g.over and g.turn == player
    tint = with_alpha(RGBA[player], 0.16)
    box = card(c, fill=tint if active else c["card"], ring=RGBA[player] if active else None,
               size_hint_y=None, height=height, spacing=dp(4))
    head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
    head.add_widget(stone(player, dp(30)))
    names = BoxLayout(orientation="vertical")
    kind = g.kind(player)
    names.add_widget(_line(g.name(player), c, 20))
    side = hm.SIDES[player] + ((", " + hm.LEVEL_NAMES[g.level]) if kind == hm.PIHOME else "")
    names.add_widget(_line(side, c, 12, color="muted", extra=False))
    head.add_widget(names)
    box.add_widget(head)
    box.add_widget(Widget())
    foot = BoxLayout(size_hint_y=None, height=dp(22))
    if active:
        word = "Thinking..." if thinking else ("Its turn" if kind == hm.PIHOME else "Your turn")
        foot.add_widget(_line(word, c, 15, color=RGBA[player]))
    else:
        foot.add_widget(_line("Won" if g.winner == player else "Waiting", c, 15,
                              color=GOLD if g.winner == player else "muted"))
    foot.add_widget(_line("%d stones" % g.stones(player), c, 12, color="muted", extra=False, halign="right"))
    box.add_widget(foot)
    return box


def score_card(c, g, sc, hint):
    """This month's score between the two names, and a line of help."""
    box = card(c, spacing=dp(4))
    head = BoxLayout(size_hint_y=None, height=dp(18), spacing=dp(6))
    head.add_widget(_icon("emoji_events", c["muted"], 15))
    head.add_widget(_line("AGAINST PIHOME" if g.against_pihome() else "THIS MONTH", c, 11, color="muted"))
    box.add_widget(head)
    row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(8))
    row.add_widget(_text(str(sc[0]), c, 28, color=RGBA[BLUE]))
    row.add_widget(_line(g.name(BLUE), c, 14))
    row.add_widget(_line(g.name(RED), c, 14, halign="right"))
    row.add_widget(_text(str(sc[1]), c, 28, color=RGBA[RED]))
    box.add_widget(row)
    box.add_widget(Widget())
    lbl = _line(hint, c, 12, color="muted", extra=False, size_hint_y=None, height=dp(34))
    lbl.shorten = False
    lbl.valign = "top"
    box.add_widget(lbl)
    return box


def aim_card(c, g, on_cancel, on_place):
    box = card(c, spacing=dp(6))
    head = BoxLayout(size_hint_y=None, height=dp(22), spacing=dp(8))
    head.add_widget(_icon("radio_button_checked", RGBA[g.turn], 18))
    head.add_widget(_line("Place here?", c, 15))
    box.add_widget(head)
    tip = _line("Press the knob, or tap it again", c, 12, color="muted", extra=False,
                size_hint_y=None, height=dp(32))
    tip.shorten, tip.valign = False, "top"
    box.add_widget(tip)
    box.add_widget(Widget())
    row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
    for b in (pill(c, "Cancel", None, on_cancel), pill(c, "Place", None, on_place, kind="accent")):
        b.size_hint_x = 1
        row.add_widget(b)
    box.add_widget(row)
    return box


def win_card(c, g, sc, on_rematch, on_new):
    """Who won, in how long, the score, Rematch (the loser starts) and New game."""
    box = card(c, padding=(dp(14), dp(16), dp(14), dp(14)), spacing=dp(6))
    trophy = Label(text=glyph("emoji_events"), font_name="MaterialIcons", font_size=sp(32), color=GOLD,
                   size_hint_y=None, height=dp(48))
    box.add_widget(trophy)
    box.add_widget(_line("%s wins" % g.name(g.winner), c, 24, size_hint_y=None, height=dp(32), halign="center"))
    box.add_widget(_line("in %s" % hm.game_minutes_text(g), c, 13, color="muted", extra=False,
                         size_hint_y=None, height=dp(18), halign="center"))
    sbox = card(c, fill=with_alpha(c["text"], 0.06), padding=(dp(12), dp(6)), radius=dp(14),
                size_hint_y=None, height=dp(48))
    row = BoxLayout(spacing=dp(6))
    row.add_widget(_text(str(sc[0]), c, 24, color=RGBA[BLUE]))
    row.add_widget(_line(g.name(BLUE), c, 13))
    row.add_widget(_line(g.name(RED), c, 13, halign="right"))
    row.add_widget(_text(str(sc[1]), c, 24, color=RGBA[RED]))
    sbox.add_widget(row)
    box.add_widget(sbox)
    box.add_widget(_line("this month", c, 12, color="muted", extra=False, size_hint_y=None, height=dp(16),
                         halign="center"))
    box.add_widget(Widget())
    loser = g.name(g.loser())
    for b in (pill(c, "Rematch, %s starts" % loser if len(loser) <= 8 else "Rematch", None, on_rematch, kind="accent"),
              pill(c, "New game", None, on_new)):
        b.size_hint_x = 1
        box.add_widget(b)
    return box


# ── New game ────────────────────────────────────────────────────────────────

class NameTile(BoxLayout):
    def __init__(self, c, player, name, sub, **kw):
        super().__init__(spacing=dp(10), padding=(dp(14), 0), size_hint_y=None, height=dp(56), **kw)
        paint(self, with_alpha(c["text"], 0.06), dp(16))
        self.add_widget(stone(player, dp(26)))
        col = BoxLayout(orientation="vertical", padding=(0, dp(8)))
        col.add_widget(_line(name, c, 16))
        col.add_widget(_line(sub, c, 12, color="muted", extra=False))
        self.add_widget(col)


class NewGameSheet(KitSheet):
    """Who's playing, the board, the names. on_start(size, players, level), on_close()."""

    SIZE_SUB = {7: "Quick, about 5 min", 9: "About 10 min", 11: "Classic, about 20 min"}

    def __init__(self, c, names, setup, in_progress=None, **kw):
        super().__init__(**kw)
        self.sheet_color, self.line_color = c["sheet"], c["line"]
        self.on_start = self.on_close = None
        self._c, self._names = c, names
        players = (setup or {}).get("players") or {}
        kinds = [v.get("kind") for v in players.values()] if isinstance(players, dict) else []
        self._mode = 1 if hm.PIHOME in kinds else 0
        self._pihome_blue = isinstance(players, dict) and (players.get("1") or {}).get("kind") == hm.PIHOME
        self._swapped = False
        self._size = (setup or {}).get("size") if (setup or {}).get("size") in hm.SIZES else names[2]
        self._level = (setup or {}).get("level") if (setup or {}).get("level") in hm.LEVELS else "medium"
        self._in_progress = in_progress
        card_ = self.ids.card
        body = BoxLayout(orientation="vertical", padding=(dp(22), dp(14), dp(22), dp(14)), spacing=dp(10),
                         size_hint=(None, None))
        card_.add_widget(body)
        card_.bind(pos=lambda *a: setattr(body, "pos", card_.pos), size=lambda *a: setattr(body, "size", card_.size))
        body.pos, body.size = card_.pos, card_.size
        self._body = body
        self._render()

    def _render(self):
        c, body = self._c, self._body
        body.clear_widgets()
        head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        head.add_widget(_line("New game", c, 22))
        seg, _ = segmented(c, ["Two players", "Against PiHome"], self._mode, self._pick_mode, height=dp(44), font=14)
        head.add_widget(seg)
        body.add_widget(head)
        body.add_widget(_line("BOARD", c, 11, color="muted", size_hint_y=None, height=dp(14)))
        tiles = BoxLayout(size_hint_y=None, height=dp(118), spacing=dp(10))
        for n in hm.SIZES:
            t = SizeTile(c, n, self.SIZE_SUB[n], selected=(n == self._size))
            t.tap_callback = lambda n=n: self._pick_size(n)
            tiles.add_widget(t)
        body.add_widget(tiles)
        if self._mode == 1:
            row = BoxLayout(size_hint_y=None, height=dp(14), spacing=dp(10))
            row.add_widget(_line("PIHOME PLAYS", c, 11, color="muted"))
            body.add_widget(row)
            seg, _ = segmented(c, ["Easy", "Medium", "Hard"], list(hm.LEVELS).index(self._level),
                               self._pick_level, height=dp(44), font=14, width=dp(330))
            body.add_widget(seg)
        body.add_widget(_line("BLUE GOES FIRST", c, 11, color="muted", size_hint_y=None, height=dp(14)))
        names = BoxLayout(size_hint_y=None, height=dp(56), spacing=dp(10))
        players = self.players()
        names.add_widget(NameTile(c, BLUE, players[BLUE]["name"], "Blue, left to right"))
        names.add_widget(circle(c, "swap_horiz", dp(44), self._swap))
        names.add_widget(NameTile(c, RED, players[RED]["name"], "Red, top to bottom"))
        body.add_widget(names)
        body.add_widget(Widget())
        foot = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        note = ("Ends the game in progress (move %d)." % self._in_progress) if self._in_progress else ""
        foot.add_widget(_line(note, c, 13, color="muted", extra=False))
        foot.add_widget(pill(c, "Cancel", None, lambda: self.on_close and self.on_close()))
        foot.add_widget(pill(c, "Start game", None, self._start, kind="accent"))
        body.add_widget(foot)

    def players(self):
        a, b = self._names[0] or "Player 1", self._names[1] or "Player 2"
        if self._mode == 1:
            you = {"name": a, "kind": hm.PERSON}
            pi = {"name": hm.PIHOME_NAME, "kind": hm.PIHOME}
            return {BLUE: pi, RED: you} if self._pihome_blue else {BLUE: you, RED: pi}
        first, second = (b, a) if self._swapped else (a, b)
        return {BLUE: {"name": first, "kind": hm.PERSON}, RED: {"name": second, "kind": hm.PERSON}}

    def _pick_mode(self, i):
        self._mode = i
        self._render()

    def _pick_size(self, n):
        self._size = n
        self._render()

    def _pick_level(self, i):
        self._level = hm.LEVELS[i]

    def _swap(self):
        if self._mode == 1:
            self._pihome_blue = not self._pihome_blue
        else:
            self._swapped = not self._swapped
        self._render()

    def _start(self):
        if self.on_start:
            self.on_start(self._size, self.players(), self._level)
