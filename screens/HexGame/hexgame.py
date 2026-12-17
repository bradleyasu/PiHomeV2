"""Hex: two players join their edges; Blue left to right, Red top to bottom.

The board on the left, the players on the right: whose turn it is gets a
ringed card. Small cells take two taps (aim, then place), or the knob: turn to
aim, press to place. Undo, a New game sheet (two players or against PiHome,
7x7 / 9x9 / 11x11), the month's score, and a lit winning path with Rematch.

The game lives in ``hexmodel.HEX`` (cache/hexgame_state.json), shared with the
Home chip and panel; PiHome's moves come from ``hexai`` on a thread; a win
fires the "A game of Hex ends" automations (``hexrules``).
"""

import random
import threading
import time

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import ColorProperty, StringProperty
from kivy.uix.widget import Widget

from components.Sheet.kitparts import pill
from components.Sheet.sheetkit import glyph, hue, sheet_colors, with_alpha
from interface.pihomescreen import PiHomeScreen
from screens.HexGame import hexai, hexmodel as hm, hexrules
from screens.HexGame import hexwidgets as hw  # noqa: F401  (registers HexBoardView for the kv)
from screens.HexGame.hexmodel import BLUE, HEX, RED
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

Builder.load_file("./screens/HexGame/hexgame.kv")

_th = Theme()
MIN_THINK_S = 0.7          # PiHome never answers faster than this: it reads as a move


def _wins(game):
    hexrules.on_game_over(game)


HEX.on_win = _wins


class HexGameScreen(PiHomeScreen):
    """Two-player Hex, or against PiHome."""

    bg_color = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    status_color = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))

    tile_color = ColorProperty([1, 1, 1, 0.1])
    hue_color = ColorProperty([1, 1, 1, 1])
    status_fill = ColorProperty([1, 1, 1, 0.08])
    header_glyph = StringProperty(glyph("hexagon"))
    status_text = StringProperty("")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._c = None
        self._sheet = None
        self._cursor = None
        self._ai_for = None            # (game id, move) PiHome is working on
        self._listening = False
        self._redraw_ev = None

    # ── Lifecycle ──

    def on_enter(self, *args):
        super().on_enter(*args)
        super().on_config_update(CONFIG)
        self._apply_colors()
        HEX.load()
        if not self._listening:
            HEX.add_listener(self._changed)
            self._listening = True
        self.ids.board.on_cell = self._tap
        self._cursor = None
        self._render()
        if HEX.game is None:
            Clock.schedule_once(lambda dt: self.new_game(), 0.2)
        self._maybe_pihome()

    def on_pre_leave(self, *args):
        if self._listening:
            HEX.remove_listener(self._changed)
            self._listening = False
        self._close_sheet()
        return super().on_pre_leave(*args)

    def on_config_update(self, config):
        super().on_config_update(config)
        if self.is_open:
            self._apply_colors()
            self._close_sheet()
            self._render()

    def _apply_colors(self):
        self._c = sheet_colors(self)
        self.tile_color = with_alpha(hue("fun"), 0.17)
        self.hue_color = hue("fun", self._c, fg=True)
        self.status_fill = with_alpha(self._c["text"], 0.08)

    def _names(self):
        size = CONFIG.get("hexgame", "board_size", "7").strip()
        return (CONFIG.get("hexgame", "p1_name", "").strip() or "Player 1",
                CONFIG.get("hexgame", "p2_name", "").strip() or "Player 2",
                int(size) if size in ("7", "9", "11") else 7)

    # ── Drawing ──

    def _changed(self):
        # From any thread: redraw once on the main thread.
        if self._redraw_ev is None:
            self._redraw_ev = Clock.schedule_once(self._redraw_now, 0)

    def _redraw_now(self, *_):
        self._redraw_ev = None
        if self.is_open:
            self._render()

    def _render(self):
        c, g = self._c, HEX.game
        if c is None:
            return
        board = self.ids.board
        board.colors = c
        if g is None:
            n = self._names()[2]
            board.game = hm.Game(n)
            board.interactive = False
        else:
            board.game = None          # same object, new stones: force a redraw
            board.game = g
            board.interactive = not g.over
        if g is not None and (g.over or (self._cursor and not g.empty(*self._cursor))):
            self._cursor = None
        board.cursor = self._cursor
        self.status_text = "" if g is None else ("Game over" if g.over else "Move %d" % g.move)
        head = self.ids.head_box
        head.clear_widgets()
        if g is not None and not g.over:
            undo = pill(c, "Undo", "undo", self.undo)
            if not g.can_undo() or HEX.thinking:
                undo.opacity, undo.tap_callback = 0.4, None
            head.add_widget(undo)
        head.add_widget(pill(c, "New game", "add", self.new_game))
        rail = self.ids.rail
        rail.clear_widgets()
        if g is None:
            rail.add_widget(Widget())
            return
        sc = HEX.score(g)
        if g.over:
            rail.add_widget(hw.win_card(c, g, sc, self.rematch, self.new_game))
            return
        first = g.turn
        rail.add_widget(hw.player_card(c, g, first, thinking=HEX.thinking, height=dp(122)))
        rail.add_widget(hw.player_card(c, g, hm.other(first), height=dp(100)))
        if self._cursor:
            rail.add_widget(hw.aim_card(c, g, self.cancel_aim, self.place_aim))
        else:
            hint = "PiHome is thinking" if HEX.thinking else (
                "Turn the knob to aim, press to place" if board.cell < hw.ONE_TAP_CELL else
                "Tap a cell, or turn the knob and press")
            rail.add_widget(hw.score_card(c, g, sc, hint))

    # ── Playing ──

    def _person_turn(self):
        g = HEX.game
        return g is not None and not g.over and not HEX.thinking and g.kind(g.turn) == hm.PERSON

    def _tap(self, r, col):
        if self._sheet is not None or not self._person_turn():
            return
        g = HEX.game
        if not g.empty(r, col):
            if self._cursor:
                self.cancel_aim()
            return
        if self._cursor == (r, col) or self.ids.board.cell >= hw.ONE_TAP_CELL:
            self._play(r, col)
        else:
            self._cursor = (r, col)
            self._render()

    def _play(self, r, col):
        self._cursor = None
        if HEX.play(r, col, HEX.game.id):
            self._maybe_pihome()
        else:
            self._render()

    def place_aim(self):
        if self._cursor and self._person_turn():
            self._play(*self._cursor)

    def cancel_aim(self):
        self._cursor = None
        self._render()

    def undo(self):
        if HEX.thinking:
            return
        self._cursor = None
        HEX.undo()

    def rematch(self):
        g = HEX.game
        if g is None:
            return
        # The loser starts, and Blue always goes first: they take Blue.
        players = {BLUE: g.players[RED], RED: g.players[BLUE]} if g.winner == BLUE else dict(g.players)
        self._start(g.size, players, g.level)

    def _start(self, size, players, level):
        self._close_sheet()
        self._cursor = None
        HEX.new_game(size, players, level)
        self._maybe_pihome()

    # ── PiHome's move ──

    def _maybe_pihome(self):
        g = HEX.game
        if g is None or not g.pihome_to_play():
            return
        key = (g.id, len(g.history))
        if self._ai_for == key:
            return
        self._ai_for = key
        HEX.set_thinking(True)
        board, player, level = [row[:] for row in g.board], g.turn, g.level

        def run():
            t = time.monotonic()
            try:
                move = hexai.choose(board, player, level, random.Random())
            except Exception as e:
                PIHOME_LOGGER.error(f"Hex: PiHome couldn't choose a move: {e}")
                move = None
            wait = MIN_THINK_S - (time.monotonic() - t)
            if wait > 0:
                time.sleep(wait)
            Clock.schedule_once(lambda dt: self._pihome_moved(key, move), 0)
        threading.Thread(target=run, daemon=True, name="hex-pihome").start()

    def _pihome_moved(self, key, move):
        self._ai_for = None
        g = HEX.game
        HEX.thinking = False
        if move is None or g is None or (g.id, len(g.history)) != key:
            HEX.changed()
            return
        if not HEX.play(move[0], move[1], g.id):
            HEX.changed()

    # ── New game sheet ──

    def new_game(self):
        if self._sheet is not None or not self.is_open:
            return
        g = HEX.game
        in_progress = len(g.history) if g is not None and not g.over and g.history else None
        sheet = hw.NewGameSheet(self._c, self._names(), HEX.last_setup, in_progress)
        sheet.on_start = self._start
        self._show_sheet(sheet)

    def _show_sheet(self, sheet):
        self._close_sheet()
        self._sheet = sheet
        sheet.on_close = self._close_sheet
        self.ids.root_layer.add_widget(sheet)
        self._nav_button(False)

    def _close_sheet(self, *_):
        sheet, self._sheet = self._sheet, None
        if sheet is None:
            return
        if sheet.parent is not None:
            sheet.parent.remove_widget(sheet)
        self._nav_button(True)

    def handle_back(self):
        if self._sheet is not None:
            self._close_sheet()
            return True
        if self._cursor:
            self.cancel_aim()
            return True
        return False

    @staticmethod
    def _nav_button(show):
        try:
            from util.helpers import get_app
            btn = get_app().menu_button
            btn.enable() if show else btn.disable()
        except Exception:
            pass

    # ── Knob: turn to aim, press to place ──

    def on_rotary_turn(self, direction, button_pressed):
        if self._sheet is not None or not self._person_turn():
            return False
        g = HEX.game
        cells = [(r, col) for r in range(g.size) for col in range(g.size) if g.board[r][col] == hm.EMPTY]
        if not cells:
            return True
        if self._cursor in cells:
            i = (cells.index(self._cursor) + direction) % len(cells)
        else:
            m = g.size // 2
            i = min(range(len(cells)), key=lambda k: abs(cells[k][0] - m) + abs(cells[k][1] - m))
        self._cursor = cells[i]
        self._render()
        return True

    def on_rotary_pressed(self):
        if self._sheet is not None:
            return False
        if self._cursor and self._person_turn():
            self.place_aim()
            return True
        if self._person_turn():
            return self.on_rotary_turn(0, False)
        return True

    def on_rotary_long_pressed(self):
        if self.handle_back():
            return True
        self.go_back()
        return True
