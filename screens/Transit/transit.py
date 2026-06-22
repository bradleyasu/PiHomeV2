"""Transit — nearby departures board + live, interpolated bus-tracking map.

Design notes (see screens/Transit + the project plan):
  * The developer API key is limited to 5 req/min and 1500/month, so every call
    is gated by `BudgetGuard` and static data (routes, shapes) is cached on disk.
  * Vehicle positions are polled slowly and `VehicleInterpolator` glides markers
    along the cached route polyline between real fixes.
  * No API calls are made while the screen is not active (all polling is started
    in `on_enter` and torn down in `on_pre_leave`).
"""

import json
import math
import os
import time
from threading import Thread

from kivy.clock import Clock
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import (BooleanProperty, ColorProperty, StringProperty)
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView

from interface.pihomescreen import PiHomeScreen
from theme.theme import Theme
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER

from screens.Transit import polyline
from screens.Transit.budget import BudgetGuard
from screens.Transit.interpolate import VehicleInterpolator
from screens.Transit.transitapi import (BudgetExceeded, TransitAPI, TransitError,
                                        TransitNotFound)

Builder.load_file("./screens/Transit/transit.kv")

_ROUTES_CACHE = "cache/transit_routes.json"
_SHAPES_CACHE = "cache/transit_shapes.json"
_SHAPE_TTL = 7 * 24 * 3600        # route shapes change rarely — cache a week
_DARK_TILES = ("https://cartodb-basemaps-{s}.global.ssl.fastly.net/"
               "dark_all/{z}/{x}/{y}.png")

# GTFS occupancy_status (0..5) -> inner-dot color, low to high.
_OCCUPANCY_COLORS = [
    (0.30, 0.80, 0.40, 1),   # 0 EMPTY
    (0.30, 0.80, 0.40, 1),   # 1 MANY_SEATS
    (0.90, 0.80, 0.30, 1),   # 2 FEW_SEATS
    (0.95, 0.55, 0.20, 1),   # 3 STANDING_ROOM
    (0.90, 0.30, 0.30, 1),   # 4 CRUSHED
    (0.80, 0.20, 0.20, 1),   # 5 FULL
]


def _hex_to_rgba(value, fallback):
    """Convert a '#RRGGBB' or 'RRGGBB' route color to an rgba tuple."""
    if not value:
        return fallback
    s = value.lstrip("#")
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0,
                int(s[4:6], 16) / 255.0, 1.0)
    except ValueError:
        return fallback


class RouteRow(ButtonBehavior, BoxLayout):
    """A tappable departures-board row for one route."""
    pass


class TransitScreen(PiHomeScreen):
    """Departures board that opens into a live route-tracking map."""

    # ── Theme ─────────────────────────────────────────────────────────
    bg_color      = ColorProperty([0.08, 0.08, 0.10, 1])
    header_color  = ColorProperty([0.12, 0.12, 0.15, 1])
    card_color    = ColorProperty([0.16, 0.16, 0.19, 1])
    text_color    = ColorProperty([1, 1, 1, 1])
    muted_color   = ColorProperty([1, 1, 1, 0.45])
    accent_color  = ColorProperty([0.25, 0.52, 1.0, 1])
    status_color  = ColorProperty([0.45, 0.45, 0.45, 1])
    warning_color = ColorProperty([0.95, 0.70, 0.20, 1])
    live_color    = ColorProperty([0.30, 0.80, 0.45, 1])

    # ── View state ────────────────────────────────────────────────────
    view_mode      = StringProperty("board")       # "board" | "map"
    info_text      = StringProperty("")
    budget_text    = StringProperty("")
    map_title_text = StringProperty("")
    map_mode         = BooleanProperty(False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._apply_theme()

        self._budget = BudgetGuard(path="cache/transit_budget.json")
        self._api = TransitAPI(budget=self._budget)

        # Runtime state
        self._routes = []                  # last nearby_routes payload
        self._selected = None              # currently tracked route dict
        self._interp = {}                  # vehicle_id -> VehicleInterpolator
        self._vehicles_unavailable = False
        self._vehicle_route_id = None      # id form that /v4/vehicles accepts
        self._mapview = None
        self._shape_layer = None
        self._vehicle_layer = None
        self._latest_fix = 0               # newest vehicle updated_at epoch

        # Clock handles
        self._veh_poll_evt = None
        self._render_evt = None
        self._board_evt = None

        self._load_config()
        Clock.schedule_once(lambda dt: self._build_board(), 0)

    # ── Theme / config ────────────────────────────────────────────────

    def _apply_theme(self):
        th = Theme()
        self.bg_color     = th.get_color(th.BACKGROUND_PRIMARY)
        self.header_color = th.get_color(th.BACKGROUND_SECONDARY)
        self.card_color   = th.get_color(th.BACKGROUND_SURFACE)
        self.text_color   = th.get_color(th.TEXT_PRIMARY)
        self.muted_color  = th.get_color(th.TEXT_SECONDARY)
        self.accent_color = th.get_color(th.ACCENT_PRIMARY)
        self.warning_color = th.get_color(th.ALERT_WARNING)
        self.live_color = th.get_color(th.ALERT_SUCCESS)

    def _load_config(self):
        self._api_key = CONFIG.get("transit", "api_key", "").strip()
        self._api.set_key(self._api_key)
        self._home_lat = self._cfg_float("home_lat", 0.0)
        self._home_lon = self._cfg_float("home_lon", 0.0)
        self._veh_interval = max(60, self._cfg_int("vehicle_poll_interval", 120))
        self._max_routes = max(1, self._cfg_int("max_routes", 12))
        self._board_ttl = max(1, self._cfg_int("board_refresh_minutes", 2)) * 60
        self._search_radius = max(150, min(1500, self._cfg_int("search_radius", 1000)))

    def _cfg_int(self, key, default):
        """Read an int setting, tolerating missing/blank/invalid values."""
        try:
            return int(str(CONFIG.get("transit", key, str(default))).strip())
        except (ValueError, TypeError):
            return default

    def _cfg_float(self, key, default):
        """Read a float setting, tolerating missing/blank/invalid values."""
        try:
            return float(str(CONFIG.get("transit", key, str(default))).strip())
        except (ValueError, TypeError):
            return default

    def on_config_update(self, config):
        old_key = getattr(self, "_api_key", "")
        self._load_config()
        if self.is_open and self.view_mode == "board" and self._api_key and self._api_key != old_key:
            Clock.schedule_once(lambda dt: self._refresh_board(force=True), 0.3)
        super().on_config_update(config)
        self._apply_theme()
        self._update_budget_text()

    # ── Lifecycle ─────────────────────────────────────────────────────

    def on_enter(self, *args):
        self._load_config()
        self._update_budget_text()
        self._show_board()
        # Opening the screen is an explicit "what's coming now" request, and
        # Transit's realtime is per-call — so pull fresh data unless we just
        # fetched it seconds ago (avoids spending on rapid in/out toggling).
        cached = self._read_cache(_ROUTES_CACHE)
        age = (time.time() - cached.get("ts", 0)) if cached else float("inf")
        self._refresh_board(force=(age > 20))
        return super().on_enter(*args)

    def on_pre_leave(self, *args):
        # Hard guarantee: zero network activity while the screen is inactive.
        self._stop_map_polling()
        self._stop_board_tick()
        return super().on_pre_leave(*args)

    # ── Budget meter ──────────────────────────────────────────────────

    def _update_budget_text(self):
        if not self._api_key:
            self.budget_text = "no API key"
            return
        self.budget_text = "{} / {} left".format(
            self._budget.month_remaining, self._budget.per_month)

    # ════════════════════════════════════════════════════════════════
    #  BOARD VIEW
    # ════════════════════════════════════════════════════════════════

    def _show_board(self):
        self.view_mode = "board"
        self.map_mode = False
        sm = self.ids.get("view_manager")
        if sm is not None:
            sm.current = "board"
        self._start_board_tick()

    def _start_board_tick(self):
        # Re-render countdowns every 30s (free); _refresh_board refetches only
        # when the cache is older than board_refresh_minutes and budget allows.
        if self._board_evt is None:
            self._board_evt = Clock.schedule_interval(self._board_tick, 30)

    def _stop_board_tick(self):
        if self._board_evt is not None:
            self._board_evt.cancel()
            self._board_evt = None

    def _board_tick(self, dt):
        if self.map_mode:
            return
        self._refresh_board(force=False)

    def _build_board(self):
        """Render board rows from `self._routes` (runs on main thread)."""
        container = self.ids.get("board_list")
        if container is None:
            return
        container.clear_widgets()

        if not self._api_key:
            container.add_widget(self._hint("Add your Transit API key in Settings."))
            return
        if not self._routes:
            container.add_widget(self._hint("No nearby routes yet."))
            return

        now = time.time()
        groups = self._grouped_directions(now)
        groups = [g for g in groups if g["departures"]]   # only rows with a bus
        if not groups:
            container.add_widget(self._hint("No upcoming departures nearby."))
            return
        for g in groups[:self._max_routes]:
            container.add_widget(self._make_group_row(g, now))

    def _stop_distance(self, stop):
        """Meters from home to a stop dict, or inf if unknown."""
        lat, lon = stop.get("stop_lat"), stop.get("stop_lon")
        if lat is None or lon is None or not self._home_lat or not self._home_lon:
            return float("inf")
        mlat = math.radians((self._home_lat + lat) / 2.0)
        dx = math.radians(lon - self._home_lon) * math.cos(mlat) * 6371000.0
        dy = math.radians(lat - self._home_lat) * 6371000.0
        return math.hypot(dx, dy)

    def _grouped_directions(self, now):
        """Collapse nearby_routes (which can list the same route several times,
        once per nearby stop) into one entry per (route, direction). Merges all
        their departures and sorts strictly by distance from home, so only the
        nearest routes lead the board."""
        groups = {}
        for route in self._routes:
            rid = route.get("global_route_id")
            for mi in route.get("merged_itineraries", []):
                d = mi.get("direction_id", 0)
                key = (rid, d)
                g = groups.get(key)
                if g is None:
                    g = {"route": route, "direction_id": d,
                         "headsign": self._headsign(mi, route),
                         "stop_name": "", "stop_dist": float("inf"), "deps": {}}
                    groups[key] = g
                # Merge departures (dedupe by time; realtime wins).
                for dep in self._collect_departures(mi):
                    g["deps"][dep["t"]] = g["deps"].get(dep["t"], False) or dep["rt"]
                # Distance from home to this direction's closest stop (the API's
                # own `distance` field is often absent, so measure it ourselves).
                cs = mi.get("closest_stop") or {}
                dist = self._stop_distance(cs)
                if dist < g["stop_dist"]:
                    g["stop_dist"] = dist
                    g["stop_name"] = cs.get("stop_name", g["stop_name"])
        result = []
        for g in groups.values():
            deps = [{"t": t, "rt": rt} for t, rt in sorted(g["deps"].items())
                    if t >= now - 60]
            g["departures"] = deps
            result.append(g)
        # Order by distance (nearest stop first) so the board shows the routes
        # actually near you — not the soonest-departing route anywhere in range.
        result.sort(key=lambda g: g["stop_dist"])
        return result

    def _hint(self, message):
        lbl = Label(text=message, font_name="Nunito", font_size="14sp",
                    color=self.muted_color, halign="center", valign="middle",
                    size_hint_y=None, height=dp(80))
        lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
        return lbl

    def _make_group_row(self, g, now):
        route = g["route"]
        row = RouteRow(orientation="horizontal", size_hint_y=None, height=dp(64),
                       padding=[dp(10), dp(6)], spacing=dp(10))
        row._route = route
        row.bind(on_release=lambda inst: self._open_route(inst._route))

        # Colored route badge.
        color = _hex_to_rgba(route.get("route_color"), self.accent_color)
        text_color = _hex_to_rgba(route.get("route_text_color"), (1, 1, 1, 1))
        badge = Label(text=(route.get("route_short_name") or "?")[:4],
                      font_name="Nunito", bold=True, font_size="16sp",
                      color=text_color, size_hint_x=None, width=dp(54),
                      halign="center", valign="middle")
        badge.bind(size=lambda w, s: setattr(w, "text_size", s))
        with badge.canvas.before:
            from kivy.graphics import Color, RoundedRectangle
            Color(*color)
            rect = RoundedRectangle(pos=badge.pos, size=badge.size, radius=[dp(6)])
        badge.bind(pos=lambda w, v: setattr(rect, "pos", v),
                   size=lambda w, v: setattr(rect, "size", v))
        row.add_widget(badge)

        # Middle: destination (headsign) + closest stop.
        # ArialUnicode handles accented headsigns/stop names (Nunito would tofu).
        mid = BoxLayout(orientation="vertical", spacing=dp(2))
        dest = Label(text="to " + g["headsign"],
                     font_name="ArialUnicode", font_size="14sp", color=self.text_color,
                     halign="left", valign="middle", shorten=True, shorten_from="right",
                     size_hint_y=None, height=dp(20))
        dest.bind(size=lambda w, s: setattr(w, "text_size", s))
        sub = Label(text=g["stop_name"], font_name="ArialUnicode", font_size="11sp",
                    color=self.muted_color, halign="left", valign="middle",
                    shorten=True, shorten_from="right", size_hint_y=None, height=dp(16))
        sub.bind(size=lambda w, s: setattr(w, "text_size", s))
        mid.add_widget(dest)
        mid.add_widget(sub)
        row.add_widget(mid)

        # Right: countdowns (+ alert glyph if any). The countdown is colored
        # "live" green when the soonest departure is realtime, else muted.
        right = BoxLayout(orientation="horizontal", size_hint_x=None, width=dp(120),
                          spacing=dp(6))
        if route.get("alerts"):
            alert = Label(text="\ue002", font_name="MaterialIcons", font_size="16sp",
                          color=self.warning_color, size_hint_x=None, width=dp(20),
                          halign="center", valign="middle")
            alert.bind(size=lambda w, s: setattr(w, "text_size", s))
            right.add_widget(alert)
        deps = g["departures"]
        soonest_rt = bool(deps) and deps[0]["rt"]
        cd = Label(text=self._countdown_text(deps, now),
                   font_name="Nunito", bold=True, font_size="15sp",
                   color=(self.live_color if soonest_rt else self.muted_color),
                   halign="right", valign="middle")
        cd.bind(size=lambda w, s: setattr(w, "text_size", s))
        right.add_widget(cd)
        row.add_widget(right)

        # Row background.
        with row.canvas.before:
            from kivy.graphics import Color, RoundedRectangle
            Color(*self.card_color)
            bg = RoundedRectangle(pos=row.pos, size=row.size, radius=[dp(8)])
        row.bind(pos=lambda w, v: setattr(bg, "pos", v),
                 size=lambda w, v: setattr(bg, "size", v))
        return row

    def _headsign(self, mi, route):
        """Destination headsign for a direction, falling back gracefully."""
        for itin in mi.get("itineraries", []):
            for key in ("merged_headsign", "headsign", "direction_headsign"):
                val = itin.get(key)
                if val:
                    return val
        return (route.get("route_long_name")
                or "Direction {}".format(mi.get("direction_id", 0)))

    def _collect_departures(self, mi):
        """Soonest upcoming departures for a direction, gathered from BOTH the
        merged-level schedule_items and each itinerary's schedule_items (a
        realtime trip can appear in one but not the other). Returns a sorted
        list of {"t": epoch, "rt": is_real_time}."""
        sources = [mi.get("schedule_items", [])]
        for itin in mi.get("itineraries", []):
            sources.append(itin.get("schedule_items", []))
        by_time = {}
        for items in sources:
            for it in items:
                if it.get("is_cancelled"):
                    continue
                dep = it.get("departure_time")
                if not dep:
                    continue
                t = int(dep)
                rt = bool(it.get("is_real_time"))
                # Prefer the realtime flag if any source marks this time realtime.
                by_time[t] = by_time.get(t, False) or rt
        return [{"t": t, "rt": rt} for t, rt in sorted(by_time.items())]

    def _countdown_text(self, departures, now):
        deps = departures[:3]
        if not deps:
            return "--"
        # Scheduled (non-realtime) times get a trailing '~' to match the app's
        # realtime/scheduled distinction.
        parts = []
        for d in deps:
            m = max(0, int((d["t"] - now) // 60))
            parts.append(str(m) + ("" if d["rt"] else "~"))
        return ", ".join(parts) + " min"

    def _refresh_board(self, force=False):
        if not self._api_key:
            self._build_board()
            return

        cached = self._read_cache(_ROUTES_CACHE)
        fresh = (cached and not force
                 and (time.time() - cached.get("ts", 0)) < self._board_ttl
                 and self._same_location(cached))
        if fresh:
            self._routes = cached.get("routes", [])
            self._build_board()
            self.info_text = "cached - tap a route to track it"
            return

        if not self._budget.can_spend(1):
            # Fall back to whatever we have cached rather than spending nothing.
            if cached:
                self._routes = cached.get("routes", [])
            self._build_board()
            self.info_text = "budget reached - showing cached data"
            return

        self.info_text = "loading nearby routes..."
        Thread(target=self._fetch_board, daemon=True).start()

    def _fetch_board(self):
        try:
            data = self._api.nearby_routes(self._home_lat, self._home_lon,
                                           max_distance=self._search_radius)
        except BudgetExceeded:
            Clock.schedule_once(lambda dt: self._board_error("budget reached"), 0)
            return
        except TransitError as exc:
            PIHOME_LOGGER.error("Transit: nearby_routes failed: {}".format(exc))
            Clock.schedule_once(lambda dt: self._board_error("could not load routes"), 0)
            return
        routes = data.get("nearby_routes", []) if isinstance(data, dict) else []
        self._write_cache(_ROUTES_CACHE, {
            "ts": time.time(), "lat": self._home_lat, "lon": self._home_lon,
            "routes": routes,
        })
        Clock.schedule_once(lambda dt: self._apply_board(routes), 0)

    def _apply_board(self, routes):
        self._routes = routes
        self._build_board()
        self.info_text = "tap a route to track it live"
        self._update_budget_text()

    def _board_error(self, message):
        self.info_text = message
        self._update_budget_text()
        self._build_board()

    # ════════════════════════════════════════════════════════════════
    #  MAP VIEW
    # ════════════════════════════════════════════════════════════════

    def _open_route(self, route):
        self._stop_board_tick()
        self._selected = route
        self.view_mode = "map"
        self.map_mode = True
        sm = self.ids.get("view_manager")
        if sm is not None:
            sm.current = "map"
        self.map_title_text = "{}  {}".format(
            route.get("route_short_name", ""),
            route.get("route_long_name", "")).strip()
        self.info_text = "loading route..."
        self._interp = {}
        self._latest_fix = 0
        self._vehicles_unavailable = False
        self._vehicle_route_id = None
        # Build the shape from cache, fetching route_details only if needed.
        Thread(target=self._prepare_route, args=(route,), daemon=True).start()

    def _prepare_route(self, route):
        rid = route.get("global_route_id")
        directions = self._load_or_fetch_shape(route)
        Clock.schedule_once(lambda dt: self._build_map(route, directions), 0)

    def _load_or_fetch_shape(self, route):
        """Return [{direction_id, points:[(lat,lon)], stops:[(lat,lon)], color}]."""
        rid = route.get("global_route_id")
        shapes = self._read_cache(_SHAPES_CACHE) or {}
        entry = shapes.get(rid)
        if entry and (time.time() - entry.get("ts", 0)) < _SHAPE_TTL:
            return self._decode_directions(entry, route)

        if not self._budget.can_spend(1):
            return []
        try:
            data = self._api.route_details(rid)
        except (TransitError, BudgetExceeded) as exc:
            PIHOME_LOGGER.error("Transit: route_details failed: {}".format(exc))
            return []

        directions = []
        for itin in (data.get("itineraries", []) if isinstance(data, dict) else []):
            directions.append({
                "direction_id": itin.get("direction_id", 0),
                "shape": itin.get("shape", ""),
                "stops": [(s.get("stop_lat"), s.get("stop_lon"))
                          for s in itin.get("stops", [])
                          if s.get("stop_lat") is not None],
            })
        shapes[rid] = {"ts": time.time(), "directions": directions}
        self._write_cache(_SHAPES_CACHE, shapes)
        return self._decode_directions(shapes[rid], route)

    def _decode_directions(self, entry, route):
        color = _hex_to_rgba(route.get("route_color"), self.accent_color)
        out = []
        for d in entry.get("directions", []):
            out.append({
                "direction_id": d.get("direction_id", 0),
                "points": polyline.decode(d.get("shape", "")),
                "stops": [(s[0], s[1]) for s in d.get("stops", [])],
                "color": color,
            })
        return out

    def _build_map(self, route, directions):
        container = self.ids.get("map_area")
        if container is None:
            return
        container.clear_widgets()
        self._mapview = None
        self._shape_layer = None
        self._vehicle_layer = None

        try:
            from kivy.garden.mapview import MapView, MapMarker, MapSource
            ShapeLayer, VehicleLayer = _layer_classes()

            center_lat, center_lon = self._route_center(route, directions)
            mv = MapView(
                lat=center_lat, lon=center_lon, zoom=14,
                map_source=MapSource(url=_DARK_TILES, attribution="",
                                     cache_key="cartodb_dark",
                                     min_zoom=11, max_zoom=17),
            )
            shape_layer = ShapeLayer()
            vehicle_layer = VehicleLayer()
            mv.add_layer(shape_layer, mode="window")
            mv.add_layer(vehicle_layer, mode="window")

            segments = [(d["points"], d["color"]) for d in directions if d["points"]]
            stops = [pt for d in directions for pt in d["stops"]]
            shape_layer.set_data(segments, stops,
                                 (self.muted_color[0], self.muted_color[1],
                                  self.muted_color[2], 0.7))

            if self._home_lat and self._home_lon:
                mv.add_marker(MapMarker(lat=self._home_lat, lon=self._home_lon))

            self._mapview = mv
            self._shape_layer = shape_layer
            self._vehicle_layer = vehicle_layer
            container.add_widget(mv)
            # Build interpolators (no fix yet) keyed per direction path.
            self._direction_paths = {d["direction_id"]: d["points"] for d in directions}
            self._start_map_polling()
        except Exception as exc:
            PIHOME_LOGGER.warn("Transit: MapView unavailable: {}".format(exc))
            container.add_widget(self._hint("Map unavailable"))

    def _route_center(self, route, directions):
        for d in directions:
            if d["points"]:
                mid = d["points"][len(d["points"]) // 2]
                return mid[0], mid[1]
        if self._home_lat and self._home_lon:
            return self._home_lat, self._home_lon
        return 45.5017, -73.5673   # Montreal fallback

    # ── Vehicle polling + interpolation ───────────────────────────────

    def _start_map_polling(self):
        self._poll_vehicles_now()
        if self._veh_poll_evt is None:
            self._veh_poll_evt = Clock.schedule_interval(
                lambda dt: self._poll_vehicles_now(), self._veh_interval)
        if self._render_evt is None:
            self._render_evt = Clock.schedule_interval(self._render_tick, 0.5)

    def _stop_map_polling(self):
        if self._veh_poll_evt is not None:
            self._veh_poll_evt.cancel()
            self._veh_poll_evt = None
        if self._render_evt is not None:
            self._render_evt.cancel()
            self._render_evt = None

    def _poll_vehicles_now(self):
        if self._selected is None or self._vehicles_unavailable:
            return
        if not self._budget.can_spend(1):
            self.info_text = "budget reached - positions paused"
            return
        Thread(target=self._fetch_vehicles, daemon=True).start()

    def _vehicle_candidates(self):
        """Route-id forms to try for /v4/vehicles. The param is named
        `global_route_id`, but the realtime system is keyed by
        `real_time_route_id` for many agencies, so we try both and remember the
        one that works to avoid re-probing (and wasting budget)."""
        if self._vehicle_route_id:
            return [self._vehicle_route_id]
        route = self._selected or {}
        out = []
        for cid in (route.get("global_route_id"), route.get("real_time_route_id")):
            if cid and cid not in out:
                out.append(cid)
        return out

    def _fetch_vehicles(self):
        # One call per route; vehicles carry their own direction_id. Try each
        # id form until one returns (or all 404).
        route = self._selected
        if route is None:
            return
        for cid in self._vehicle_candidates():
            try:
                data = self._api.vehicles(cid)
            except BudgetExceeded:
                return
            except TransitNotFound:
                continue   # this id form has no feed — try the next
            except TransitError as exc:
                PIHOME_LOGGER.warn("Transit: vehicles unavailable: {}".format(exc))
                return
            self._vehicle_route_id = cid    # lock in the working id form
            vehicles = data.get("vehicles", []) if isinstance(data, dict) else []
            Clock.schedule_once(lambda dt, v=vehicles: self._apply_vehicles(v), 0)
            return
        # Every id form 404'd — no realtime vehicles via the API for this route.
        Clock.schedule_once(lambda dt: self._mark_unavailable(), 0)

    def _mark_unavailable(self):
        """This route has no realtime vehicle feed — halt polling, keep line/stops."""
        self._stop_map_polling()
        self._vehicles_unavailable = True
        if self._vehicle_layer is not None:
            self._vehicle_layer.set_vehicles([])
        self.info_text = "Live bus positions not offered by this agency - showing route & stops"

    def _apply_vehicles(self, vehicles):
        paths = getattr(self, "_direction_paths", {})
        # Fall back to any available path if a vehicle's direction has no shape.
        any_path = next((p for p in paths.values() if p), [])
        for v in vehicles:
            vid = v.get("vehicle_id")
            lat, lon = v.get("latitude"), v.get("longitude")
            if vid is None or lat is None or lon is None:
                continue
            path = paths.get(v.get("direction_id", 0)) or any_path
            interp = self._interp.get(vid)
            if interp is None:
                interp = VehicleInterpolator(path)
                self._interp[vid] = interp
            t = v.get("updated_at") or time.time()
            interp.update(lat, lon, t)
            interp.meta = {
                "color": self._selected_color(),
                "occupancy": v.get("occupancy_status"),
            }
            self._latest_fix = max(self._latest_fix, int(t))
        self._update_budget_text()

    def _selected_color(self):
        if self._selected:
            return _hex_to_rgba(self._selected.get("route_color"), self.accent_color)
        return tuple(self.accent_color)

    def _render_tick(self, dt):
        if self._vehicle_layer is None:
            return
        now = time.time()
        drawables = []
        for interp in self._interp.values():
            pos = interp.position_at(now)
            if pos is None:
                continue
            occ = interp.meta.get("occupancy")
            inner = _OCCUPANCY_COLORS[occ] if isinstance(occ, int) and 0 <= occ < len(_OCCUPANCY_COLORS) else None
            drawables.append({"lat": pos[0], "lon": pos[1],
                              "color": interp.meta.get("color", tuple(self.accent_color)),
                              "inner": inner})
        self._vehicle_layer.set_vehicles(drawables)
        # Data-age readout.
        if self._latest_fix:
            age = max(0, int(now - self._latest_fix))
            count = len(drawables)
            self.info_text = "{} live - updated {}s ago".format(count, age)
        elif self._vehicles_unavailable:
            self.info_text = "Live bus positions not offered by this agency - showing route & stops"
        elif not self._interp:
            self.info_text = "waiting for live vehicles..."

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
        if self.view_mode == "board":
            sv = self.ids.get("board_scroll")
            if isinstance(sv, ScrollView):
                sv.scroll_y = min(1.0, max(0.0, sv.scroll_y - direction * 0.12))
                return True
        return False

    def on_rotary_pressed(self):
        if self.view_mode == "map":
            self._poll_vehicles_now()
        else:
            self._refresh_board(force=True)
        return True

    def on_rotary_long_pressed(self):
        if self.view_mode == "map":
            self.show_board()
        else:
            self.go_back()
        return True

    # ── Public (KV back button) ───────────────────────────────────────

    def show_board(self):
        self._stop_map_polling()
        self._selected = None
        area = self.ids.get("map_area")
        if area is not None:
            area.clear_widgets()
        self._mapview = None
        self._vehicle_layer = None
        self._shape_layer = None
        self._show_board()
        self._update_budget_text()
        self.info_text = "tap a route to track it live"


# ════════════════════════════════════════════════════════════════════
#  Map layers (window mode — redrawn on every pan/zoom and render tick)
#
#  Defined lazily: importing kivy.garden.mapview spins up an SDL2 Window, so we
#  must not import it at module load time (mirrors UberEats' lazy import). The
#  classes are built on first map open and cached here.
# ════════════════════════════════════════════════════════════════════

_LAYER_CLASSES = None


def _layer_classes():
    """Build & cache (ShapeLayer, VehicleLayer) on first use."""
    global _LAYER_CLASSES
    if _LAYER_CLASSES is not None:
        return _LAYER_CLASSES

    from kivy.garden.mapview import MapLayer
    from kivy.graphics import Color, Ellipse, Line

    class ShapeLayer(MapLayer):
        """Draws the route polyline(s) and stop dots."""

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._segments = []
            self._stops = []
            self._stop_color = (1, 1, 1, 0.6)

        def set_data(self, segments, stops, stop_color):
            self._segments = segments
            self._stops = stops
            self._stop_color = stop_color
            self.reposition()

        def reposition(self):
            mv = self.parent
            if mv is None:
                return
            self.canvas.clear()
            with self.canvas:
                for points, rgba in self._segments:
                    pts = []
                    for lat, lon in points:
                        x, y = mv.get_window_xy_from(lat, lon, mv.zoom)
                        pts += [x, y]
                    if len(pts) >= 4:
                        Color(*rgba)
                        Line(points=pts, width=dp(2))
                Color(*self._stop_color)
                r = dp(2.5)
                for lat, lon in self._stops:
                    x, y = mv.get_window_xy_from(lat, lon, mv.zoom)
                    Ellipse(pos=(x - r, y - r), size=(2 * r, 2 * r))

    class VehicleLayer(MapLayer):
        """Draws live (interpolated) vehicle dots."""

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self._vehicles = []

        def set_vehicles(self, vehicles):
            self._vehicles = vehicles
            self.reposition()

        def reposition(self):
            mv = self.parent
            if mv is None:
                return
            self.canvas.clear()
            r = dp(7)
            ri = dp(3)
            with self.canvas:
                for v in self._vehicles:
                    x, y = mv.get_window_xy_from(v["lat"], v["lon"], mv.zoom)
                    Color(0, 0, 0, 0.55)
                    Ellipse(pos=(x - r - dp(1.5), y - r - dp(1.5)),
                            size=(2 * (r + dp(1.5)), 2 * (r + dp(1.5))))
                    Color(*v["color"])
                    Ellipse(pos=(x - r, y - r), size=(2 * r, 2 * r))
                    inner = v.get("inner")
                    if inner:
                        Color(*inner)
                        Ellipse(pos=(x - ri, y - ri), size=(2 * ri, 2 * ri))

    _LAYER_CLASSES = (ShapeLayer, VehicleLayer)
    return _LAYER_CLASSES
