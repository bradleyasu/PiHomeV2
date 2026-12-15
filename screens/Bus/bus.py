"""PRT: when to leave for your buses, from Pittsburgh Regional Transit's BusTime API.

The board puts the next bus you can still walk to in a big "Leave in" card and
lists every route at your stops by when you'd need to go. Tapping a route opens
its line with the live buses on it and the next arrivals; PRT's detours and
notices open in a sheet.

  * Predictions refresh every minute while the screen is open, and live bus
    positions every 15 seconds while a route is open. Nothing is fetched while
    the screen is closed (the Home chip has its own, slower schedule).
  * Route names, colours and shapes are cached for a week (prtapi.py).
  * All the logic lives in prtboard.py, which is Kivy-free and unit tested.
"""

import time
from datetime import datetime
from threading import Thread

from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Line, PopMatrix, PushMatrix, Rotate, Triangle
from kivy.lang import Builder
from kivy.metrics import dp, sp
from kivy.properties import (BooleanProperty, ColorProperty, NumericProperty,
                             ObjectProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label
from kivy.uix.widget import Widget

from interface.pihomescreen import PiHomeScreen
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

from screens.Bus import prtboard as board
from screens.Bus.prtapi import CLIENT, PrtError, patterns_by_route, patterns_for, settings, stop_index

Builder.load_file("./screens/Bus/bus.kv")

_PREDICT_EVERY = 60          # seconds between prediction fetches
_VEHICLES_EVERY = 15         # seconds between bus positions on the route view
_TICK = 15                   # countdowns are redrawn from the cache this often
_LIVE_MAX_AGE = 3 * 60
_RING_WINDOW = 15.0          # the ring fills over the last 15 minutes
_DEFAULT_BADGE = (0.22, 0.36, 0.43, 1)


def _clock(ts):
    return datetime.fromtimestamp(ts).strftime("%I:%M %p").lstrip("0")


def _alpha(rgba, a):
    return list(rgba[:3]) + [a]


# ── Widgets ──────────────────────────────────────────────────────────────

class PrtBadge(Label):
    bg = ColorProperty(_DEFAULT_BADGE)
    radius = NumericProperty(dp(9))


class PrtRing(Widget):
    frac = NumericProperty(0)
    color = ColorProperty([1, 1, 1, 1])
    track = ColorProperty([1, 1, 1, 0.1])
    hole = ColorProperty([0, 0, 0, 1])
    thickness = NumericProperty(dp(7))


class PrtHeroCard(ButtonBehavior, BoxLayout):
    pass


class PrtAlertButton(ButtonBehavior, BoxLayout):
    glyph = StringProperty("")
    text = StringProperty("")
    tint = ColorProperty([1, 0.8, 0.4, 1])
    ground = ColorProperty([0, 0, 0, 1])

    def on_touch_down(self, touch):
        if not self.text:          # collapsed: never take a touch
            return False
        return super().on_touch_down(touch)


class PrtRow(ButtonBehavior, BoxLayout):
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


class PrtDepRow(BoxLayout):
    mins = StringProperty("")
    at = StringProperty("")
    load = StringProperty("")
    status = StringProperty("")
    status_c = ColorProperty([1, 1, 1, 1])
    dot_c = ColorProperty([0, 0, 0, 0])
    text_c = ColorProperty([1, 1, 1, 1])
    muted_c = ColorProperty([1, 1, 1, 0.6])
    fill_c = ColorProperty([1, 1, 1, 0.04])
    border_c = ColorProperty([1, 1, 1, 0.07])
    ground_c = ColorProperty([0, 0, 0, 1])


class PrtAlertItem(BoxLayout):
    glyph = StringProperty("")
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


class PrtAlertSheet(FloatLayout):
    """A route's service notices over the screen. Tap outside or press to close."""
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


class PrtRouteMap(Widget):
    """The route's line, its stops, your stop and the live buses, fitted to the widget."""
    line_c = ColorProperty(_DEFAULT_BADGE)
    hi_c = ColorProperty([0.43, 0.6, 0.67, 1])
    stop_c = ColorProperty([1, 1, 1, 0.6])
    ground_c = ColorProperty([0.12, 0.13, 0.14, 1])
    me_c = ColorProperty([1, 0.65, 0.5, 1])
    end_c = ColorProperty([1, 1, 1, 1])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._points, self._stops, self._me = [], [], None
        self._buses, self._mine = [], ""
        self.bind(pos=self._redraw, size=self._redraw, line_c=self._redraw, me_c=self._redraw,
                  hi_c=self._redraw, stop_c=self._redraw, ground_c=self._redraw)

    def set_route(self, points, stops, me):
        self._points, self._stops, self._me = points or [], stops or [], me
        self._redraw()

    def set_buses(self, buses, mine=""):
        self._buses, self._mine = buses or [], mine
        self._redraw()

    def clear(self):
        self._buses = []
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
            # live buses: the one you'd catch last, so it sits on top
            for lat, lon, hdg, vid in sorted(self._buses, key=lambda b: b[3] == self._mine):
                x, y = xy(lat, lon)
                mine = vid == self._mine
                fill = self.me_c if mine else self.line_c
                rad = dp(10) if mine else dp(8)
                # heading arrow (0 = north, clockwise)
                PushMatrix()
                Rotate(angle=-hdg, origin=(x, y))
                Color(*self.end_c)
                Triangle(points=[x - dp(5), y + rad - dp(1), x + dp(5), y + rad - dp(1),
                                 x, y + rad + dp(7)])
                PopMatrix()
                Color(*self.end_c)
                Ellipse(pos=(x - rad - dp(2), y - rad - dp(2)), size=(2 * rad + dp(4), 2 * rad + dp(4)))
                Color(*fill)
                Ellipse(pos=(x - rad, y - rad), size=(2 * rad, 2 * rad))


# ── The screen ───────────────────────────────────────────────────────────

class BusScreen(PiHomeScreen):
    """Your PRT buses, sorted by when to leave, with a live route view and notices."""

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

    # Header / footer
    count_text = StringProperty("")
    feed_text = StringProperty("")
    feed_color = ColorProperty([1, 1, 1, 0.4])
    foot_text = StringProperty("Times include your walk")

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
    h_alert_glyph = StringProperty("")
    h_alert_c = ColorProperty([1, 0.8, 0.4, 1])
    h_load = StringProperty("")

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
    r_alert_glyph = StringProperty("")
    r_alert_c = ColorProperty([1, 0.8, 0.4, 1])
    map_text = StringProperty("")
    bus_count = NumericProperty(0)
    bus_legend = StringProperty("")

    view_mode = StringProperty("board")        # "board" | "route"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._prd_entry = None
        self._static = CLIENT.cached_static()
        self._stops_ll = stop_index(self._static)
        self._sb = []
        self._fetching = False
        self._error = ""
        self._rows = []
        self._row_widgets = []
        self._hint = None
        self._sel_key = None
        self._route_row = None
        self._sheet = None
        self._tick_evt = None
        self._veh_evt = None
        self._veh_fetching = False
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
        self._key, self._routes, self._stops, self._home_lat, self._home_lon = settings(CONFIG)
        self.foot_text = "Times include your walk" if self._home_lat else "Set a home location to count the walk"

    def on_config_update(self, config):
        old = (self._key, self._routes, self._stops)
        self._load_config()
        if self.is_open and (self._key, self._routes, self._stops) != old:
            self._prd_entry = None
            Clock.schedule_once(lambda dt: self._refresh(force=True), 0.3)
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
        self._refresh(force=True)
        if self._tick_evt is None:
            self._tick_evt = Clock.schedule_interval(lambda dt: self._refresh(), _TICK)

    def on_pre_leave(self, *args):
        if self._tick_evt is not None:
            self._tick_evt.cancel()
            self._tick_evt = None
        self._stop_vehicles()
        self.close_alerts()
        return super().on_pre_leave(*args)

    # ── Data ──────────────────────────────────────────────────────────

    def _refresh(self, force=False):
        """Redraw from what we have, and fetch when it's a minute old."""
        if not (self._key and self._stops):
            self._render()
            return
        if self._prd_entry is None:
            self._prd_entry = CLIENT.cached_predictions(self._routes, self._stops)
        age = time.time() - (self._prd_entry or {}).get("ts", 0)
        if (force and age > 20 or age >= _PREDICT_EVERY) and not self._fetching:
            self._fetching = True
            Thread(target=self._fetch, daemon=True, name="prt-board").start()
        self._render()

    def _fetch(self):
        args = (self._key, list(self._routes), list(self._stops))
        entry, static, sb, error = None, None, None, ""
        try:
            static = CLIENT.ensure_static(args[0], args[1] or [])
        except Exception as exc:
            PIHOME_LOGGER.warn("PRT: route data failed: {}".format(exc))
        try:
            sb = CLIENT.bulletins(args[0], args[1]) if args[1] else []
        except PrtError as exc:
            PIHOME_LOGGER.warn("PRT: bulletins failed: {}".format(exc))
        try:
            if board.parse_variants(CONFIG.get("prt", "variants", ""), args[1]):
                CLIENT.fetch_vehicles(args[0], args[1])     # they name each 87's branch
        except PrtError as exc:
            PIHOME_LOGGER.warn("PRT: bus positions failed: {}".format(exc))
        try:
            entry = CLIENT.fetch_predictions(*args)
        except PrtError as exc:
            PIHOME_LOGGER.error("PRT: predictions failed: {}".format(exc))
            error = str(exc) if len(str(exc)) < 40 else "PRT error"
        except OSError as exc:
            PIHOME_LOGGER.warn("PRT: cache write failed: {}".format(exc))
        Clock.schedule_once(lambda dt: self._apply_fetch(entry, static, sb, error), 0)

    def _apply_fetch(self, entry, static, sb, error):
        self._fetching = False
        self._error = error
        if entry is not None:
            self._prd_entry = entry
        if static is not None:
            self._static = static
            self._stops_ll = stop_index(static)
        if sb is not None:
            self._sb = sb
        self._render()

    # ── Rendering ─────────────────────────────────────────────────────

    def _render(self):
        now = time.time()
        alerts = board.bulletins_by_route(self._sb, self._routes) if self._routes else {}
        prd = (self._prd_entry or {}).get("prd", [])
        variants = board.parse_variants(CONFIG.get("prt", "variants", ""), self._routes)
        tagger = board.make_tagger(variants, patterns_by_route(self._static),
                                   CLIENT.cached_vehicles(self._routes, 150)) if variants else None
        self._rows = board.leave_rows(prd, self._stops_ll, self._home_lat, self._home_lon, now, alerts,
                                      tagger=tagger)
        keys = [self._key_of(r) for r in self._rows]
        if self._sel_key not in keys:
            self._sel_key = keys[0] if keys else None
        self._render_header(now)
        self._render_rows(now)
        self._render_hero(now)
        if self.view_mode == "route" and self._route_row is not None:
            fresh = next((r for r in self._rows if self._key_of(r) == self._key_of(self._route_row)), None)
            if fresh is not None:
                self._route_row = fresh
            self._render_route_deps(now)

    @staticmethod
    def _key_of(row):
        return (row["rt"], row["dir"])

    def _selected_row(self):
        return next((r for r in self._rows if self._key_of(r) == self._sel_key), None)

    def _render_header(self, now):
        n = len(self._rows)
        self.count_text = ("%d route%s, by when to leave" % (n, "" if n == 1 else "s")) if n else ""
        ts = (self._prd_entry or {}).get("ts", 0)
        if not self._key:
            self.feed_text, self.feed_color = "No API key", _alpha(self.muted_color, 0.5)
        elif self._fetching and not ts:
            self.feed_text, self.feed_color = "Loading...", _alpha(self.muted_color, 0.5)
        elif not ts:
            self.feed_text, self.feed_color = self._error or "No data yet", _alpha(self.muted_color, 0.5)
        elif self._error:
            self.feed_text = "%s, as of %s" % (self._error, _clock(ts))
            self.feed_color = self.warn_color
        elif now - ts < _LIVE_MAX_AGE:
            self.feed_text, self.feed_color = "Live, " + _clock(ts), self.live_color
        else:
            self.feed_text = "As of " + _clock(ts)
            self.feed_color = _alpha(self.muted_color, 0.5)

    def _status(self, dep):
        kind, text = board.departure_status(dep)
        return text, (self.warn_color if kind == board.STATUS_LATE else self.live_color), kind

    def _badge_colors(self, rt):
        raw = board.hex_rgba(self._static.get("colors", {}).get(rt), _DEFAULT_BADGE)
        bg = board.badge_color(raw)
        return bg, board.text_on(bg)

    def _render_rows(self, now):
        box = self.ids.get("rows")
        if box is None:
            return
        while len(self._row_widgets) > len(self._rows):
            box.remove_widget(self._row_widgets.pop())
        while len(self._row_widgets) < len(self._rows):
            w = PrtRow()
            w.bind(on_release=self._row_tapped)
            box.add_widget(w)
            self._row_widgets.append(w)
        if self._hint is not None and self._hint.parent is not None:
            self._hint.parent.remove_widget(self._hint)
        if not self._rows:
            box.add_widget(self._make_hint())
        for row, w in zip(self._rows, self._row_widgets):
            sel = self._key_of(row) == self._sel_key
            w._row = row
            w.name = row["name"]
            w.headsign = row["headsign"]
            w.badge_bg, w.badge_fg = self._badge_colors(row["rt"])
            w.has_alert = any(a["serious"] for a in row["alerts"])
            w.text_c, w.muted_c, w.warn_c = self.text_color, self.muted_color, self.warn_color
            w.sub = ("%d min walk to %s" % (row["walk"], row["stop"])) if row["walk"] else row["stop"]
            if row["catch"] is None:
                mins = board.minutes_until(row["deps"][0]["t"], now)
                w.when, w.cap, w.when_c = "%d min" % max(0, mins), "too soon", self.muted_color
            elif row["leave"] <= 0:
                w.when, w.cap, w.when_c = "Now", "leave now", self.accent_color
            else:
                w.when, w.cap, w.when_c = "%d min" % row["leave"], "leave in", self.text_color
            w.ground_c = self.bg_color
            w.fill_c = _alpha(self.accent_color, 0.08) if sel else _alpha(self.text_color, 0.04)
            w.border_c = _alpha(self.accent_color, 0.40) if sel else _alpha(self.text_color, 0.07)

    def _make_hint(self):
        if not self._key or not self._stops:
            msg = "Add your PRT API key, routes and stop numbers in Settings."
        elif self._fetching and not self._prd_entry:
            msg = "Asking PRT about your stops..."
        elif self._error and not self._prd_entry:
            msg = "Couldn't reach PRT: %s" % self._error
        else:
            msg = "No buses on their way to your stops right now.\nPRT predicts about an hour ahead."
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
            self.h_walk = self.h_bus = self.h_stop = self.h_later = self.h_alert = self.h_load = ""
            self.h_name = ""
            self.h_headsign = "Nothing coming" if self._key and self._stops else "Set up PRT in Settings"
            return
        self.h_name = row["name"]
        self.h_badge_bg, self.h_badge_fg = self._badge_colors(row["rt"])
        self.h_headsign = row["headsign"]
        self.h_stop = "From " + row["stop"] if row["stop"] else ""
        self.h_walk = "%d min walk" % row["walk"] if row["walk"] else "Walk unknown"
        later = board.later_text(row, now)
        self.h_later = "Later: " + later if later else ""
        dep = row["catch"] or row["deps"][0]
        bus = max(0, board.minutes_until(dep["t"], now))
        self.h_bus = "Bus in %d min" % bus if bus else "Bus due now"
        self.h_load = dep.get("load", "")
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
        self.h_alert_c = self._alert_color(row)

    @staticmethod
    def _alert_glyph(row):
        alerts = row.get("alerts") or []
        if alerts and alerts[0]["tag"] == "DETOUR":
            return ""
        return "" if alerts and alerts[0]["serious"] else ""

    def _alert_color(self, row):
        alerts = row.get("alerts") or []
        return self.warn_color if alerts and alerts[0]["serious"] else self.early_color

    # ── Selection ─────────────────────────────────────────────────────

    def _row_tapped(self, w):
        row = getattr(w, "_row", None)
        if row is None:
            return
        if self._key_of(row) == self._sel_key:
            self.open_route(row)
            return
        self._sel_key = self._key_of(row)
        self._render()

    def _move_selection(self, direction):
        if not self._rows:
            return
        keys = [self._key_of(r) for r in self._rows]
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
        self._stop_vehicles()
        self.view_mode = "board"
        self._route_row = None
        sm = self.ids.get("view_manager")
        if sm is not None:
            sm.current = "board"

    def open_route(self, row):
        self.close_alerts()
        self._route_row = row
        self.view_mode = "route"
        self.r_name = row["name"]
        self.r_badge_bg, self.r_badge_fg = self._badge_colors(row["rt"])
        self.r_line_hi = [min(1.0, c + (1 - c) * 0.35) for c in self.r_badge_bg[:3]] + [1]
        self.r_long = board.ascii_text(self._static.get("names", {}).get(row["rt"])).upper() \
            or row["dir"].upper()
        self.r_headsign = "to " + row["headsign"]
        self.r_end = row["headsign"]
        self.r_walk = ("%d min walk to %s" % (row["walk"], row["stop"])) if row["walk"] else row["stop"]
        self.r_note = ""
        self.r_alert = board.alerts_summary(row)
        self.r_alert_glyph = self._alert_glyph(row)
        self.r_alert_c = self._alert_color(row)
        self.bus_count, self.bus_legend = 0, ""
        sm = self.ids.get("view_manager")
        if sm is not None:
            sm.current = "route"
        self._render_route_deps(time.time())
        self.ids.route_map.clear()
        from screens.Bus.widgets.departures_widget import bus_pattern
        pat = bus_pattern(row, CLIENT.cached_vehicles(self._routes, 150), patterns_for(self._static, row["rt"]))
        if pat is None:
            self.map_text = "No route map yet"
        else:
            self.map_text = ""
            me = (row["stop_lat"], row["stop_lon"]) if row["stop_lat"] is not None else None
            self.ids.route_map.set_route(pat["points"], [(s[0], s[1]) for s in pat["stops"]], me)
        self._stop_vehicles()
        self._poll_vehicles()
        self._veh_evt = Clock.schedule_interval(lambda dt: self._poll_vehicles(), _VEHICLES_EVERY)

    def _render_route_deps(self, now):
        box = self.ids.get("route_deps")
        row = self._route_row
        if box is None or row is None:
            return
        box.clear_widgets()
        upcoming = [d for d in row["deps"] if d["t"] >= now - 30][:3]
        for d in upcoming:
            mins = max(0, board.minutes_until(d["t"], now))
            text, color, _ = self._status(d)
            reachable = row["walk"] is None or mins >= row["walk"]
            at = _clock(d["t"]) + (" - " + d["tag"] if d.get("tag") else "")
            w = PrtDepRow(mins="%d [size=%d]min[/size]" % (mins, int(sp(12))), at=at,
                          load=d.get("load", ""))
            w.text_c = self.text_color if reachable else self.muted_color
            w.muted_c = self.muted_color
            w.fill_c = _alpha(self.text_color, 0.04)
            w.border_c = _alpha(self.text_color, 0.07)
            w.ground_c = self.bg_color
            if not reachable:
                w.status, w.status_c, w.dot_c = "Too soon", self.muted_color, [0, 0, 0, 0]
            else:
                w.status, w.status_c, w.dot_c = text, color, color
            box.add_widget(w)
        if not upcoming:
            box.add_widget(PrtDepRow(mins="--", at="No buses predicted", text_c=self.muted_color,
                                     muted_c=self.muted_color, fill_c=_alpha(self.text_color, 0.04),
                                     ground_c=self.bg_color, border_c=_alpha(self.text_color, 0.07)))

    # ── Live buses ──

    def _stop_vehicles(self):
        if self._veh_evt is not None:
            self._veh_evt.cancel()
            self._veh_evt = None

    def _poll_vehicles(self):
        row = self._route_row
        if row is None or self._veh_fetching or not self._key:
            return
        self._veh_fetching = True
        Thread(target=self._fetch_vehicles, args=(row,), daemon=True, name="prt-vehicles").start()

    def _fetch_vehicles(self, row):
        try:
            vehicles, ok = CLIENT.vehicles(self._key, row["rt"]), True
        except PrtError as exc:
            PIHOME_LOGGER.warn("PRT: vehicles failed: {}".format(exc))
            vehicles, ok = [], False
        Clock.schedule_once(lambda dt: self._show_vehicles(row, vehicles, ok), 0)

    def _show_vehicles(self, row, vehicles, ok):
        self._veh_fetching = False
        if self._route_row is None or self._key_of(self._route_row) != self._key_of(row):
            return                      # the person moved on
        buses = board.vehicles_for(vehicles, row["dir"])
        mine = (self._route_row.get("catch") or {}).get("vid", "")
        self.ids.route_map.set_buses(buses, mine)
        n = len(buses)
        self.bus_count = n
        self.bus_legend = ("%d live bus%s" % (n, "" if n == 1 else "es")) if n else ""
        if not ok:
            self.r_note = "Couldn't get bus positions from PRT just now."
        elif not n:
            self.r_note = "No buses running this way right now."
        else:
            catch = any(b[3] == mine for b in buses)
            self.r_note = ("Your bus is the highlighted one. " if catch else "") + \
                "Positions update every 15 seconds."

    # ════════════════════════════════════════════════════════════════
    #  NOTICES
    # ════════════════════════════════════════════════════════════════

    def open_alerts(self):
        row = self._route_row if self.view_mode == "route" else self._selected_row()
        if row is None or not row["alerts"] or self._sheet is not None:
            return
        th = Theme()
        sheet = PrtAlertSheet(name=row["name"], headsign=row["headsign"])
        sheet.badge_bg, sheet.badge_fg = self._badge_colors(row["rt"])
        n = len(row["alerts"])
        sheet.sub = "%d service notice%s from PRT" % (n, "" if n == 1 else "s")
        sheet.text_c, sheet.muted_c = self.text_color, self.muted_color
        bg = th.get_color(th.BACKGROUND_PRIMARY)
        sheet.card_c = [bg[i] + (self.text_color[i] - bg[i]) * 0.06 for i in range(3)] + [1]
        sheet.border_c = _alpha(self.text_color, 0.10)
        for a in row["alerts"]:
            item = PrtAlertItem(tag=a["tag"], title=a["title"], body=a["text"])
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
