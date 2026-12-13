"""Transit: when to leave for the buses near home.

The board (board A on the design canvas) puts the next bus you can still walk to
in a big "Leave in" card and lists every nearby route by when you'd need to go.
Tapping a route opens its line, your stop and the next buses (board D); service
alerts open in a sheet (board E).

Design notes:
  * The developer API key is limited to 5 req/min and 1500/month, so every call
    is gated by `BudgetGuard` and static data (routes, shapes) is cached on disk.
  * No API calls are made while the screen is not active (polling starts in
    `on_enter` and stops in `on_pre_leave`).
  * All the logic (walking time, lateness, sorting, alerts) lives in board.py,
    which is Kivy-free and unit tested.
"""

import json
import os
import time
from datetime import datetime
from threading import Thread

from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Line
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import (BooleanProperty, ColorProperty, ListProperty,
                             NumericProperty, ObjectProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from interface.pihomescreen import PiHomeScreen
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

from screens.Transit import board, polyline
from screens.Transit.budget import shared_guard
from screens.Transit.transitapi import BudgetExceeded, TransitAPI, TransitError

Builder.load_file("./screens/Transit/transit.kv")

_ROUTES_CACHE = "cache/transit_routes.json"
_SHAPES_CACHE = "cache/transit_shapes.json"
_SHAPE_TTL = 7 * 24 * 3600        # route shapes change rarely: cache a week
_LIVE_MAX_AGE = 10 * 60           # older data is shown "as of", not "live"
_RING_WINDOW = 15.0               # the ring fills over the last 15 minutes
_DEFAULT_BADGE = (0.22, 0.36, 0.43, 1)


def _hex_to_rgba(value, fallback):
    """Convert a '#RRGGBB' or 'RRGGBB' route color to an rgba tuple."""
    s = (value or "").lstrip("#")
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0,
                int(s[4:6], 16) / 255.0, 1.0)
    except ValueError:
        return fallback


def _clock(ts):
    return datetime.fromtimestamp(ts).strftime("%I:%M %p").lstrip("0")


def _alpha(rgba, a):
    return list(rgba[:3]) + [a]


# ── Widgets ──────────────────────────────────────────────────────────────

class RouteBadge(Label):
    bg = ColorProperty(_DEFAULT_BADGE)
    radius = NumericProperty(dp(9))


class LeaveRing(Widget):
    frac = NumericProperty(0)
    color = ColorProperty([1, 1, 1, 1])
    track = ColorProperty([1, 1, 1, 0.1])
    hole = ColorProperty([0, 0, 0, 1])
    thickness = NumericProperty(dp(7))


class HeroCard(ButtonBehavior, BoxLayout):
    pass


class AlertButton(ButtonBehavior, BoxLayout):
    glyph = StringProperty("")
    text = StringProperty("")
    tint = ColorProperty([1, 0.8, 0.4, 1])
    ground = ColorProperty([0, 0, 0, 1])

    def on_touch_down(self, touch):
        if not self.text:          # collapsed: never take a touch
            return False
        return super().on_touch_down(touch)


class TransitRow(ButtonBehavior, BoxLayout):
    name = StringProperty("")
    headsign = StringProperty("")
    sub = StringProperty("")
    when = StringProperty("")
    cap = StringProperty("")
    has_alert = BooleanProperty(False)
    badge_bg = ColorProperty(_DEFAULT_BADGE)
    badge_fg = ColorProperty([1, 1, 1, 1])
    text_c = ColorProperty([1, 1, 1, 1])
    muted_c = ColorProperty([1, 1, 1, 0.6])
    warn_c = ColorProperty([1, 0.8, 0.4, 1])
    when_c = ColorProperty([1, 1, 1, 1])
    fill_c = ColorProperty([1, 1, 1, 0.04])
    border_c = ColorProperty([1, 1, 1, 0.07])
    ground_c = ColorProperty([0, 0, 0, 1])


class DepRow(BoxLayout):
    mins = StringProperty("")
    at = StringProperty("")
    status = StringProperty("")
    status_c = ColorProperty([1, 1, 1, 1])
    dot_c = ColorProperty([0, 0, 0, 0])
    text_c = ColorProperty([1, 1, 1, 1])
    muted_c = ColorProperty([1, 1, 1, 0.6])
    fill_c = ColorProperty([1, 1, 1, 0.04])
    border_c = ColorProperty([1, 1, 1, 0.07])
    ground_c = ColorProperty([0, 0, 0, 1])


class AlertItem(BoxLayout):
    glyph = StringProperty("")
    tag = StringProperty("")
    posted = StringProperty("")
    title = StringProperty("")
    body = StringProperty("")
    tint = ColorProperty([1, 0.8, 0.4, 1])
    text_c = ColorProperty([1, 1, 1, 1])
    soft_c = ColorProperty([1, 1, 1, 0.8])
    muted_c = ColorProperty([1, 1, 1, 0.6])
    fill_c = ColorProperty([1, 1, 1, 0.04])
    border_c = ColorProperty([1, 1, 1, 0.07])
    ground_c = ColorProperty([0, 0, 0, 1])


class TransitAlertSheet(FloatLayout):
    """A route's service alerts over the screen. Tap outside or press to close."""
    name = StringProperty("")
    headsign = StringProperty("")
    sub = StringProperty("")
    badge_bg = ColorProperty(_DEFAULT_BADGE)
    badge_fg = ColorProperty([1, 1, 1, 1])
    card_c = ColorProperty([0.13, 0.14, 0.15, 1])
    border_c = ColorProperty([1, 1, 1, 0.10])
    text_c = ColorProperty([1, 1, 1, 1])
    muted_c = ColorProperty([1, 1, 1, 0.6])
    on_close = ObjectProperty(None, allownone=True)

    def close(self):
        if self.on_close:
            self.on_close()

    def scroll(self, direction):
        sv = self.ids.scroll
        if sv.height < self.ids.alert_list.height:
            step = dp(80) / max(1, self.ids.alert_list.height - sv.height)
            sv.scroll_y = max(0.0, min(1.0, sv.scroll_y - direction * step))

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return False
        if not self.ids.card.collide_point(*touch.pos):
            self.close()
            return True
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True


class RouteMap(Widget):
    """The route's line, its stops and your stop, fitted to the widget."""
    line_c = ColorProperty(_DEFAULT_BADGE)
    hi_c = ColorProperty([0.43, 0.6, 0.67, 1])
    stop_c = ColorProperty([1, 1, 1, 0.6])
    ground_c = ColorProperty([0.12, 0.13, 0.14, 1])
    me_c = ColorProperty([1, 0.65, 0.5, 1])
    end_c = ColorProperty([1, 1, 1, 1])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._points, self._stops, self._me = [], [], None
        self.bind(pos=self._redraw, size=self._redraw, line_c=self._redraw, me_c=self._redraw,
                  hi_c=self._redraw, stop_c=self._redraw, ground_c=self._redraw)

    def set_route(self, points, stops, me):
        self._points, self._stops, self._me = points or [], stops or [], me
        self._redraw()

    def clear(self):
        self.set_route([], [], None)

    def _redraw(self, *_):
        self.canvas.clear()
        if len(self._points) < 2 or self.width < 10:
            return
        fit = board.fit_points(self._points, self.width, self.height, dp(28))
        ox, oy = self.x, self.y

        def xy(lat, lon):
            x, y = fit(lat, lon)
            return ox + x, oy + y
        flat = []
        for lat, lon in self._points:
            flat.extend(xy(lat, lon))
        with self.canvas:
            Color(*self.line_c)
            Line(points=flat, width=dp(4.5), joint="round", cap="round")
            Color(*self.hi_c)
            Line(points=flat, width=dp(1.5), joint="round", cap="round")
            r, ri = dp(3.2), dp(1.8)
            for lat, lon in self._stops:
                x, y = xy(lat, lon)
                Color(*self.stop_c)
                Ellipse(pos=(x - r, y - r), size=(2 * r, 2 * r))
                Color(*self.ground_c)
                Ellipse(pos=(x - ri, y - ri), size=(2 * ri, 2 * ri))
            Color(*self.end_c)
            for lat, lon in (self._points[0], self._points[-1]):
                x, y = xy(lat, lon)
                Ellipse(pos=(x - dp(7), y - dp(7)), size=(dp(14), dp(14)))
            if self._me:
                x, y = xy(*self._me)
                Color(*self.me_c)
                Line(circle=(x, y, dp(12)), width=dp(2))
                Ellipse(pos=(x - dp(5), y - dp(5)), size=(dp(10), dp(10)))


# ── The screen ───────────────────────────────────────────────────────────

class TransitScreen(PiHomeScreen):
    """Nearby buses, sorted by when to leave, with a route view and alerts."""

    _th = Theme()
    bg_color      = ColorProperty(_th.get_color(_th.BACKGROUND_PRIMARY))
    header_color  = ColorProperty(_th.get_color(_th.BACKGROUND_SECONDARY))
    text_color    = ColorProperty(_th.get_color(_th.TEXT_PRIMARY))
    muted_color   = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    accent_color  = ColorProperty(_th.get_color(_th.ACCENT_PRIMARY))
    status_color  = ColorProperty(_th.get_color(_th.TEXT_SECONDARY))
    soft_color    = ColorProperty([1, 1, 1, 0.8])
    warn_color    = ColorProperty(_th.get_color(_th.ALERT_WARNING))
    live_color    = ColorProperty(_th.get_color(_th.ALERT_SUCCESS))
    early_color   = ColorProperty(_th.get_color(_th.ALERT_INFO))
    map_color     = ColorProperty([0.12, 0.13, 0.14, 1])

    # Header
    count_text = StringProperty("")
    feed_text = StringProperty("")
    feed_color = ColorProperty([1, 1, 1, 0.4])

    # The "Leave in" card
    h_status = StringProperty("")
    h_status_color = ColorProperty([1, 1, 1, 1])
    h_big = StringProperty("--")
    h_big_size = NumericProperty(sp(52))
    h_big_color = ColorProperty([1, 1, 1, 1])
    h_unit = StringProperty("")
    h_frac = NumericProperty(0)
    h_walk = StringProperty("")
    h_bus = StringProperty("")
    h_name = StringProperty("")
    h_badge_bg = ColorProperty(_DEFAULT_BADGE)
    h_badge_fg = ColorProperty([1, 1, 1, 1])
    h_headsign = StringProperty("")
    h_stop = StringProperty("")
    h_later = StringProperty("")
    h_alert = StringProperty("")
    h_alert_glyph = StringProperty("")

    # The route view
    r_name = StringProperty("")
    r_long = StringProperty("")
    r_headsign = StringProperty("")
    r_badge_bg = ColorProperty(_DEFAULT_BADGE)
    r_badge_fg = ColorProperty([1, 1, 1, 1])
    r_line_hi = ColorProperty([0.43, 0.6, 0.67, 1])
    r_walk = StringProperty("")
    r_end = StringProperty("")
    r_note = StringProperty("")
    r_alert = StringProperty("")
    r_alert_glyph = StringProperty("")
    map_text = StringProperty("")

    view_mode = StringProperty("board")        # "board" | "route"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._budget = shared_guard()
        self._api = TransitAPI(budget=self._budget)
        self._routes = []
        self._fetched_at = 0
        self._fetching = False
        self._error = ""
        self._rows = []
        self._row_widgets = []
        self._sel_key = None
        self._route_row = None
        self._sheet = None
        self._board_evt = None
        self._apply_theme()
        self._load_config()

    # ── Theme / config ────────────────────────────────────────────────

    def _apply_theme(self):
        th = Theme()
        self.warn_color = th.get_color(th.ALERT_WARNING)
        self.live_color = th.get_color(th.ALERT_SUCCESS)
        self.early_color = th.get_color(th.ALERT_INFO)
        self.soft_color = _alpha(th.get_color(th.TEXT_PRIMARY), 0.78)
        bg = th.get_color(th.BACKGROUND_PRIMARY)
        txt = th.get_color(th.TEXT_PRIMARY)
        # the map's ground: the background nudged a little toward the text colour
        self.map_color = [bg[i] + (txt[i] - bg[i]) * 0.04 for i in range(3)] + [1]

    def _load_config(self):
        self._api_key = CONFIG.get("transit", "api_key", "").strip()
        self._api.set_key(self._api_key)
        self._home_lat = self._cfg_float("home_lat", 0.0)
        self._home_lon = self._cfg_float("home_lon", 0.0)
        self._max_routes = max(1, self._cfg_int("max_routes", 12))
        self._max_walk = max(1, self._cfg_int("max_walk_minutes", 15))
        self._board_ttl = max(1, self._cfg_int("board_refresh_minutes", 2)) * 60
        self._search_radius = max(150, min(1500, self._cfg_int("search_radius", 1000)))

    def _cfg_int(self, key, default):
        try:
            return int(str(CONFIG.get("transit", key, str(default))).strip())
        except (ValueError, TypeError):
            return default

    def _cfg_float(self, key, default):
        try:
            return float(str(CONFIG.get("transit", key, str(default))).strip())
        except (ValueError, TypeError):
            return default

    def on_config_update(self, config):
        old_key = getattr(self, "_api_key", "")
        self._load_config()
        if self.is_open and self._api_key and self._api_key != old_key:
            Clock.schedule_once(lambda dt: self._refresh_board(force=True), 0.3)
        super().on_config_update(config)
        self._apply_theme()
        if self.is_open:
            self._render()

    # ── Lifecycle ─────────────────────────────────────────────────────

    def on_enter(self, *args):
        super().on_enter(*args)
        self._load_config()
        super().on_config_update(CONFIG)
        self._apply_theme()
        self.show_board()
        # Opening the screen asks "what's coming now", so pull fresh data unless
        # it was fetched seconds ago (rapid in/out shouldn't spend the budget).
        cached = self._read_cache(_ROUTES_CACHE)
        age = (time.time() - cached.get("ts", 0)) if cached else float("inf")
        self._refresh_board(force=(age > 20))
        if self._board_evt is None:
            self._board_evt = Clock.schedule_interval(lambda dt: self._refresh_board(), 30)

    def on_pre_leave(self, *args):
        if self._board_evt is not None:
            self._board_evt.cancel()
            self._board_evt = None
        self.close_alerts()
        return super().on_pre_leave(*args)

    # ── Data ──────────────────────────────────────────────────────────

    def _refresh_board(self, force=False):
        """Redraw from the cache (free) and fetch when it is stale and the budget allows."""
        if not self._api_key:
            self._routes, self._fetched_at = [], 0
            self._render()
            return
        cached = self._read_cache(_ROUTES_CACHE)
        if cached and self._same_location(cached):
            self._routes = cached.get("routes", [])
            self._fetched_at = cached.get("ts", 0)
        stale = force or not cached or (time.time() - self._fetched_at) >= self._board_ttl
        if stale and not self._fetching:
            if self._budget.can_spend(1):
                self._fetching = True
                Thread(target=self._fetch_board, daemon=True, name="transit-board").start()
            else:
                self._error = "Budget used up"
        self._render()

    def _fetch_board(self):
        error = ""
        routes = None
        try:
            data = self._api.nearby_routes(self._home_lat, self._home_lon,
                                           max_distance=self._search_radius)
            routes = data.get("nearby_routes", []) if isinstance(data, dict) else []
            self._write_cache(_ROUTES_CACHE, {"ts": time.time(), "lat": self._home_lat,
                                              "lon": self._home_lon, "routes": routes})
        except BudgetExceeded:
            error = "Budget used up"
        except TransitError as exc:
            PIHOME_LOGGER.error("Transit: nearby_routes failed: {}".format(exc))
            error = "Offline"
        Clock.schedule_once(lambda dt: self._apply_fetch(routes, error), 0)

    def _apply_fetch(self, routes, error):
        self._fetching = False
        self._error = error
        if routes is not None:
            self._routes, self._fetched_at = routes, time.time()
        self._render()

    # ── Rendering ─────────────────────────────────────────────────────

    def _render(self):
        now = time.time()
        rows = board.leave_rows(self._routes, self._home_lat, self._home_lon, now,
                                max_walk=self._max_walk)
        self._rows = rows[:self._max_routes]
        keys = [self._key(r) for r in self._rows]
        if self._sel_key not in keys:
            self._sel_key = keys[0] if keys else None
        self._render_header(now)
        self._render_rows(now)
        self._render_hero(now)
        if self.view_mode == "route" and self._route_row is not None:
            fresh = next((r for r in self._rows if self._key(r) == self._key(self._route_row)), None)
            if fresh is not None:
                self._route_row = fresh
            self._render_route_deps(now)

    @staticmethod
    def _key(row):
        return (row["rid"], row["direction_id"])

    def _selected_row(self):
        return next((r for r in self._rows if self._key(r) == self._sel_key), None)

    def _render_header(self, now):
        n = len(self._rows)
        self.count_text = ("%d nearby, by when to leave" % n) if n else ""
        if not self._api_key:
            self.feed_text, self.feed_color = "No API key", _alpha(self.muted_color, 0.5)
        elif self._fetching and not self._fetched_at:
            self.feed_text, self.feed_color = "Loading...", _alpha(self.muted_color, 0.5)
        elif not self._fetched_at:
            self.feed_text, self.feed_color = self._error or "No data yet", _alpha(self.muted_color, 0.5)
        elif self._error:
            self.feed_text = "%s, as of %s" % (self._error, _clock(self._fetched_at))
            self.feed_color = self.warn_color
        elif now - self._fetched_at < _LIVE_MAX_AGE:
            self.feed_text, self.feed_color = "Live, " + _clock(self._fetched_at), self.live_color
        else:
            self.feed_text = "As of " + _clock(self._fetched_at)
            self.feed_color = _alpha(self.muted_color, 0.5)

    def _status(self, dep):
        kind, text = board.departure_status(dep)
        color = {board.STATUS_LATE: self.warn_color, board.STATUS_EARLY: self.early_color,
                 board.STATUS_LIVE: self.live_color}.get(kind, self.muted_color)
        if dep.get("last"):
            text = "Last bus, " + text.lower() if kind != board.STATUS_SCHEDULED else "Last bus"
        return text, color, kind

    def _badge_colors(self, row):
        route = row["route"]
        return (_hex_to_rgba(route.get("route_color"), _DEFAULT_BADGE),
                _hex_to_rgba(route.get("route_text_color"), (1, 1, 1, 1)))

    def _render_rows(self, now):
        box = self.ids.get("rows")
        if box is None:
            return
        while len(self._row_widgets) > len(self._rows):
            box.remove_widget(self._row_widgets.pop())
        while len(self._row_widgets) < len(self._rows):
            w = TransitRow()
            w.bind(on_release=self._row_tapped)
            box.add_widget(w)
            self._row_widgets.append(w)
        hint = getattr(self, "_hint", None)
        if hint is not None and hint.parent is not None:
            hint.parent.remove_widget(hint)
        if not self._rows:
            box.add_widget(self._make_hint())
        for row, w in zip(self._rows, self._row_widgets):
            sel = self._key(row) == self._sel_key
            w._row = row
            w.name = row["name"]
            w.headsign = row["headsign"]
            w.badge_bg, w.badge_fg = self._badge_colors(row)
            w.has_alert = bool(row["alerts"])
            w.text_c, w.muted_c, w.warn_c = self.text_color, self.muted_color, self.warn_color
            walk = "%d min walk to %s" % (row["walk"], row["stop"]) if row["walk"] else row["stop"]
            if row["catch"] is None:
                mins = board.minutes_until(row["deps"][0]["t"], now)
                w.when, w.cap, w.when_c = "%d min" % max(0, mins), "too soon", self.muted_color
            elif row["leave"] <= 0:
                w.when, w.cap, w.when_c = "Now", "leave now", self.accent_color
            else:
                w.when, w.cap, w.when_c = "%d min" % row["leave"], "leave in", self.text_color
            w.sub = walk
            w.ground_c = self.bg_color
            w.fill_c = _alpha(self.accent_color, 0.08) if sel else _alpha(self.text_color, 0.04)
            w.border_c = _alpha(self.accent_color, 0.40) if sel else _alpha(self.text_color, 0.07)

    def _make_hint(self):
        if not self._api_key:
            msg = "Add your Transit API key and home location in Settings."
        elif self._fetching and not self._routes:
            msg = "Looking for buses near home..."
        elif not self._routes:
            msg = "No nearby routes yet."
        else:
            msg = "No buses within a %d minute walk right now." % self._max_walk
        lbl = Label(text=msg, font_name="NunitoSemiBold", font_size=sp(14),
                    color=self.muted_color, halign="center", valign="middle",
                    size_hint_y=None, height=dp(120))
        lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        self._hint = lbl
        return lbl

    def _render_hero(self, now):
        row = self._selected_row()
        if row is None:
            self.h_status, self.h_big, self.h_unit, self.h_frac = "", "--", "", 0
            self.h_big_size, self.h_big_color = sp(52), self.muted_color
            self.h_walk = self.h_bus = self.h_stop = self.h_later = self.h_alert = ""
            self.h_name = ""
            self.h_headsign = "Nothing to catch" if self._api_key else "Set up Transit in Settings"
            return
        self.h_name = row["name"]
        self.h_badge_bg, self.h_badge_fg = self._badge_colors(row)
        self.h_headsign = row["headsign"]
        self.h_stop = "From " + row["stop"] if row["stop"] else ""
        self.h_walk = "%d min walk" % row["walk"] if row["walk"] else "Walk unknown"
        later = board.later_text(row, now)
        self.h_later = "Later: " + later if later else ""
        dep = row["catch"] or row["deps"][0]
        bus = max(0, board.minutes_until(dep["t"], now))
        self.h_bus = "Bus in %d min" % bus if bus else "Bus due now"
        self.h_status, self.h_status_color, _ = self._status(dep)
        if row["catch"] is None:
            self.h_big, self.h_unit, self.h_frac = "--", "too soon", 0
            self.h_big_size, self.h_big_color = sp(52), self.muted_color
        elif row["leave"] <= 0:
            self.h_big, self.h_unit, self.h_frac = "Now", "go now", 1
            self.h_big_size, self.h_big_color = sp(38), self.accent_color
        else:
            self.h_big, self.h_unit = str(row["leave"]), "min"
            self.h_frac = max(0.04, min(1.0, 1 - row["leave"] / _RING_WINDOW))
            self.h_big_size, self.h_big_color = sp(52), self.text_color
        self.h_alert = board.alerts_summary(row)
        self.h_alert_glyph = self._alert_glyph(row)

    @staticmethod
    def _alert_glyph(row):
        alerts = row.get("alerts") or []
        if alerts and alerts[0]["tag"] == "DETOUR":
            return ""
        return ""

    # ── Selection ─────────────────────────────────────────────────────

    def _row_tapped(self, w):
        row = getattr(w, "_row", None)
        if row is None:
            return
        if self._key(row) == self._sel_key:
            self.open_route(row)
            return
        self._sel_key = self._key(row)
        self._render()

    def _move_selection(self, direction):
        if not self._rows:
            return
        keys = [self._key(r) for r in self._rows]
        i = keys.index(self._sel_key) if self._sel_key in keys else 0
        i = max(0, min(len(keys) - 1, i + direction))
        self._sel_key = keys[i]
        self._render()
        sv = self.ids.get("list_scroll")
        if sv is not None and i < len(self._row_widgets):
            sv.scroll_to(self._row_widgets[i], padding=dp(6), animate=False)

    def open_selected(self):
        row = self._selected_row()
        if row is not None:
            self.open_route(row)

    # ════════════════════════════════════════════════════════════════
    #  ROUTE VIEW
    # ════════════════════════════════════════════════════════════════

    def show_board(self):
        self.close_alerts()
        self.view_mode = "board"
        self._route_row = None
        sm = self.ids.get("view_manager")
        if sm is not None:
            sm.current = "board"

    def open_route(self, row):
        self.close_alerts()
        self._route_row = row
        self.view_mode = "route"
        route = row["route"]
        self.r_name = row["name"]
        self.r_badge_bg, self.r_badge_fg = self._badge_colors(row)
        self.r_line_hi = [min(1.0, c + (1 - c) * 0.35) for c in self.r_badge_bg[:3]] + [1]
        self.r_long = board.ascii_text(route.get("route_long_name")).upper()
        self.r_headsign = "to " + row["headsign"]
        self.r_end = row["headsign"]
        self.r_walk = ("%d min walk to %s" % (row["walk"], row["stop"])) if row["walk"] else row["stop"]
        agency = board.ascii_text(route.get("route_network_name")) or "The agency"
        self.r_note = "The map shows the route and your stop. Times come from %s." % agency
        self.r_alert = board.alerts_summary(row)
        self.r_alert_glyph = self._alert_glyph(row)
        sm = self.ids.get("view_manager")
        if sm is not None:
            sm.current = "route"
        self._render_route_deps(time.time())
        self.map_text = "Loading the route..."
        self.ids.route_map.clear()
        Thread(target=self._prepare_route, args=(row,), daemon=True, name="transit-route").start()

    def _render_route_deps(self, now):
        box = self.ids.get("route_deps")
        row = self._route_row
        if box is None or row is None:
            return
        box.clear_widgets()
        upcoming = [d for d in row["deps"] if d["t"] >= now - 30][:3]
        for d in upcoming:
            mins = max(0, board.minutes_until(d["t"], now))
            text, color, kind = self._status(d)
            reachable = row["walk"] is None or mins >= row["walk"]
            w = DepRow(mins="%d [size=%d]min[/size]" % (mins, int(sp(12))), at=_clock(d["t"]))
            w.text_c = self.text_color if reachable else self.muted_color
            w.muted_c = self.muted_color
            w.fill_c = _alpha(self.text_color, 0.04)
            w.border_c = _alpha(self.text_color, 0.07)
            w.ground_c = self.bg_color
            if not reachable:
                w.status, w.status_c, w.dot_c = "Too soon", self.muted_color, [0, 0, 0, 0]
            else:
                w.status, w.status_c = text, color
                w.dot_c = color if kind != board.STATUS_SCHEDULED else [0, 0, 0, 0]
            box.add_widget(w)
        if not upcoming:
            box.add_widget(DepRow(mins="--", at="No more buses listed", text_c=self.muted_color,
                                  muted_c=self.muted_color, fill_c=_alpha(self.text_color, 0.04),
                                  ground_c=self.bg_color,
                                  border_c=_alpha(self.text_color, 0.07)))

    def _prepare_route(self, row):
        directions = self._load_or_fetch_shape(row["route"])
        Clock.schedule_once(lambda dt: self._show_shape(row, directions), 0)

    def _show_shape(self, row, directions):
        if self._route_row is not row:
            return                      # the person moved on
        shape = board.pick_shape(directions, row["direction_id"], row["stop_lat"], row["stop_lon"])
        if shape is None:
            self.map_text = "No route map available"
            return
        me = (row["stop_lat"], row["stop_lon"]) if row["stop_lat"] is not None else None
        self.map_text = ""
        self.ids.route_map.set_route(shape["points"], shape["stops"], me)

    def _load_or_fetch_shape(self, route):
        """Decoded shapes ``[{direction_id, points, stops}]``, cached a week."""
        rid = route.get("global_route_id")
        shapes = self._read_cache(_SHAPES_CACHE) or {}
        entry = shapes.get(rid)
        if entry and (time.time() - entry.get("ts", 0)) < _SHAPE_TTL:
            return self._decode_directions(entry)
        if not self._budget.can_spend(1):
            return self._decode_directions(entry) if entry else []
        try:
            data = self._api.route_details(rid)
        except (TransitError, BudgetExceeded) as exc:
            PIHOME_LOGGER.error("Transit: route_details failed: {}".format(exc))
            return self._decode_directions(entry) if entry else []
        directions = []
        for itin in (data.get("itineraries", []) if isinstance(data, dict) else []):
            directions.append({
                "direction_id": itin.get("direction_id", 0),
                "shape": itin.get("shape", ""),
                "stops": [(s.get("stop_lat"), s.get("stop_lon"))
                          for s in itin.get("stops", []) if s.get("stop_lat") is not None],
            })
        shapes[rid] = {"ts": time.time(), "directions": directions}
        self._write_cache(_SHAPES_CACHE, shapes)
        return self._decode_directions(shapes[rid])

    @staticmethod
    def _decode_directions(entry):
        out = []
        for d in (entry or {}).get("directions", []):
            try:
                points = polyline.decode(d.get("shape", ""))
            except Exception:
                points = []
            out.append({"direction_id": d.get("direction_id", 0), "points": points,
                        "stops": [(s[0], s[1]) for s in d.get("stops", [])]})
        return out

    # ════════════════════════════════════════════════════════════════
    #  ALERTS
    # ════════════════════════════════════════════════════════════════

    def open_alerts(self):
        row = self._route_row if self.view_mode == "route" else self._selected_row()
        if row is None or not row["alerts"] or self._sheet is not None:
            return
        now = time.time()
        th = Theme()
        sheet = TransitAlertSheet(name=row["name"], headsign=row["headsign"])
        sheet.badge_bg, sheet.badge_fg = self._badge_colors(row)
        agency = board.ascii_text(row["route"].get("route_network_name")) or "the agency"
        n = len(row["alerts"])
        sheet.sub = "%d service alert%s from %s" % (n, "" if n == 1 else "s", agency)
        sheet.text_c, sheet.muted_c = self.text_color, self.muted_color
        bg = th.get_color(th.BACKGROUND_PRIMARY)
        sheet.card_c = [bg[i] + (self.text_color[i] - bg[i]) * 0.06 for i in range(3)] + [1]
        sheet.border_c = _alpha(self.text_color, 0.10)
        for a in row["alerts"]:
            item = AlertItem(tag=a["tag"], title=a["title"], body=a["text"],
                             posted=board.posted_text(a["posted"], now))
            item.glyph = "" if a["tag"] == "DETOUR" else ("" if a["serious"] else "")
            item.tint = self.warn_color if a["serious"] else self.early_color
            item.text_c, item.muted_c = self.text_color, self.muted_color
            item.soft_c = self.soft_color
            item.fill_c = _alpha(self.text_color, 0.04)
            item.border_c = _alpha(self.text_color, 0.07)
            item.ground_c = sheet.card_c
            sheet.ids.alert_list.add_widget(item)
        sheet.on_close = self.close_alerts
        self._sheet = sheet
        self.add_widget(sheet)

    def close_alerts(self):
        if self._sheet is not None:
            if self._sheet.parent is not None:
                self._sheet.parent.remove_widget(self._sheet)
            self._sheet = None

    # ── Cache helpers ─────────────────────────────────────────────────

    def _same_location(self, cached):
        try:
            return (abs(cached.get("lat", 1e9) - self._home_lat) < 1e-4
                    and abs(cached.get("lon", 1e9) - self._home_lon) < 1e-4)
        except TypeError:
            return False

    def _read_cache(self, path):
        try:
            with open(path) as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return None

    def _write_cache(self, path, data):
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                json.dump(data, fh)
        except OSError as exc:
            PIHOME_LOGGER.warn("Transit: cache write failed: {}".format(exc))

    # ── Rotary encoder ────────────────────────────────────────────────

    def on_rotary_turn(self, direction, button_pressed):
        if self._sheet is not None:
            self._sheet.scroll(direction)
        elif self.view_mode == "board":
            self._move_selection(direction)
        return True

    def on_rotary_pressed(self):
        if self._sheet is not None:
            self.close_alerts()
        elif self.view_mode == "route":
            self.show_board()
        else:
            self.open_selected()
        return True

    def on_rotary_long_pressed(self):
        if self._sheet is not None:
            self.close_alerts()
        elif self.view_mode == "route":
            self.show_board()
        else:
            self.go_back()
        return True
