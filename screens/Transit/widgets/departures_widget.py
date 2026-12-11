"""Home widget: next departures on the nearest transit route, as a strip chip.

Declared in ``screens/Transit/manifest.json`` (``"widgets"``).

The Transit developer key allows only 1500 calls a month, and Home is on screen
most of the day, so this widget is deliberately frugal:

* Countdowns are recomputed every 30s from the departure times already in the
  board cache (``cache/transit_routes.json``), which costs nothing.
* It refetches only while visible, when that cache is older than the
  ``home_widget_refresh_minutes`` setting (default 60), outside quiet hours, and
  while more than ``RESERVE`` calls are left this month for the screen itself.
* It spends from the same ``shared_guard()`` as the screen, and writes the same
  cache, so opening the screen right after a widget fetch is free and vice versa.
"""

import json
import os
import threading
import time

from util.configuration import CONFIG
from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK
from util.phlog import PIHOME_LOGGER

ROUTES_CACHE = "cache/transit_routes.json"
DEFAULT_REFRESH_MIN = 60
MIN_REFRESH_MIN = 30
RESERVE = 400                 # calls/month kept back for the Transit screen
QUIET_HOURS = (0, 6)          # no widget fetches from midnight to 6 AM
REALTIME_MAX_AGE = 10 * 60    # older realtime predictions are shown as scheduled
TICK_SECONDS = 30


def _cfg_float(key):
    try:
        return float(str(CONFIG.get("transit", key, "")).strip())
    except (TypeError, ValueError):
        return 0.0


def _cfg_int(key, default):
    try:
        return int(str(CONFIG.get("transit", key, str(default))).strip())
    except (TypeError, ValueError):
        return default


def departures_chip(routes, home_lat, home_lon, now, fetched_at):
    """Map cached nearby_routes data to a ``stat`` payload. Pure, unit-tested.

    Shows the nearest route/direction that still has a departure coming up.
    Realtime flags older than REALTIME_MAX_AGE are dropped, so a stale
    prediction is marked '~' (scheduled) rather than passed off as live.
    """
    from screens.Transit import board

    if not routes:
        return {"key": "TRANSIT", "value": "--", "tone": "default"}
    stale = now - (fetched_at or 0) > REALTIME_MAX_AGE
    for g in board.grouped_directions(routes, home_lat, home_lon, now):
        deps = [d for d in g["departures"] if d["t"] >= now]
        if not deps:
            continue
        if stale:
            deps = [{"t": d["t"], "rt": False} for d in deps]
        name = (g["route"].get("route_short_name") or "").strip()
        sign = g["headsign"]
        # Some agencies' headsigns already read "Outbound to X"; don't double the "to".
        joiner = " " if (" to " in f" {sign.lower()}") else " to "
        key = f"{name}{joiner}{sign}" if name else sign
        return {"key": key, "value": board.countdown_text(deps, now),
                "tone": "good" if deps[0]["rt"] else "default"}
    return {"key": "TRANSIT", "value": "No departures soon", "tone": "default"}


def should_fetch(cache_age, refresh_min, month_remaining, hour):
    """Whether the widget may spend an API call now. Pure, unit-tested."""
    if QUIET_HOURS[0] <= hour < QUIET_HOURS[1]:
        return False
    if month_remaining <= RESERVE:
        return False
    return cache_age >= max(MIN_REFRESH_MIN, refresh_min) * 60


class DeparturesWidget(HomeWidgetProvider):
    def __init__(self):
        self._tick = None
        self._fetching = False
        self._cache = None
        self._cache_mtime = None
        self._api = None

    # ── Config / cache ──

    @staticmethod
    def _settings():
        return (CONFIG.get("transit", "api_key", "").strip(),
                _cfg_float("home_lat"), _cfg_float("home_lon"))

    def _read_cache(self):
        try:
            mtime = os.path.getmtime(ROUTES_CACHE)
        except OSError:
            self._cache, self._cache_mtime = None, None
            return None
        if mtime != self._cache_mtime:
            try:
                with open(ROUTES_CACHE) as fh:
                    self._cache = json.load(fh)
            except (OSError, ValueError):
                self._cache = None
            self._cache_mtime = mtime
        return self._cache

    # ── Provider contract ──

    def status(self):
        key, lat, lon = self._settings()
        return STATUS_OK if key and lat and lon else STATUS_NEEDS_SETUP

    def snapshot(self):
        _, lat, lon = self._settings()
        cache = self._read_cache() or {}
        if cache and not (abs(cache.get("lat", 1e9) - lat) < 1e-4
                          and abs(cache.get("lon", 1e9) - lon) < 1e-4):
            cache = {}          # cached for a different home location
        return departures_chip(cache.get("routes"), lat, lon, time.time(), cache.get("ts"))

    def sample(self):
        return {"key": "54 to Oakland", "value": "4, 19~ min"}

    def on_visible(self):
        if self._tick is None:
            from kivy.clock import Clock
            self._tick = Clock.schedule_interval(lambda dt: self._on_tick(), TICK_SECONDS)
        self._on_tick()

    def on_hidden(self):
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None

    # ── Refresh (main thread decides, background thread fetches) ──

    def _on_tick(self):
        self.publish()
        if self._fetching or self.status() != STATUS_OK:
            return
        from screens.Transit.budget import shared_guard
        cache = self._read_cache() or {}
        age = time.time() - cache.get("ts", 0)
        refresh = _cfg_int("home_widget_refresh_minutes", DEFAULT_REFRESH_MIN)
        guard = shared_guard()
        if not should_fetch(age, refresh, guard.month_remaining, time.localtime().tm_hour):
            return
        if not guard.can_spend(1):
            return
        self._fetching = True
        threading.Thread(target=self._fetch, daemon=True, name="transit-widget").start()

    def _fetch(self):
        from screens.Transit.budget import shared_guard
        from screens.Transit.transitapi import TransitAPI, TransitError
        key, lat, lon = self._settings()
        radius = max(150, min(1500, _cfg_int("search_radius", 1000)))
        try:
            if self._api is None:
                self._api = TransitAPI(budget=shared_guard())
            self._api.set_key(key)
            data = self._api.nearby_routes(lat, lon, max_distance=radius,
                                           max_num_departures=5)
            routes = data.get("nearby_routes", []) if isinstance(data, dict) else []
            os.makedirs(os.path.dirname(ROUTES_CACHE), exist_ok=True)
            with open(ROUTES_CACHE, "w") as fh:
                json.dump({"ts": time.time(), "lat": lat, "lon": lon, "routes": routes}, fh)
        except (TransitError, OSError) as e:
            PIHOME_LOGGER.warn(f"Transit widget: refresh failed: {e}")
        finally:
            self._fetching = False
            self.publish()
