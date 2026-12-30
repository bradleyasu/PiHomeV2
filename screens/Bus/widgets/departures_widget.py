"""Home widget: when to leave for the next PRT bus you can make, and the base
every PRT Home widget shares.

Declared in ``screens/Bus/manifest.json`` (``"widgets"``). Countdowns are redrawn
every 30s from the shared prediction cache (free); while a widget is on screen it
refetches every ``REFRESH`` seconds outside quiet hours. The PRT screen writes the
same cache, so whichever fetched last is reused by the other. Widgets that show
where buses are (``live``) also refresh the shared bus positions each minute, in
one call for every route; with branches named (``[prt] variants``, e.g. 87S/87M)
positions are refreshed with the predictions too, since they name the branch.

Every widget reads :func:`context`: the cached data plus the user's preferred
direction (``[prt] direction``), branch names and the buses they passed on.
"""

import threading
import time

from util.configuration import CONFIG
from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OK
from util.phlog import PIHOME_LOGGER

REFRESH = 2 * 60             # seconds between fetches while the chip is visible
QUIET_HOURS = (1, 5)         # PRT runs very little overnight
LIVE_MAX_AGE = 5 * 60
TICK_SECONDS = 30
RING_WINDOW = 15.0           # the ring fills over the last 15 minutes before you leave
TIMELINE_MINUTES = 60
VEHICLE_REFRESH = 60         # live widgets: bus positions once a minute while shown
VEHICLE_MAX_AGE = 150        # older positions aren't drawn or used to name a branch

# One fetch at a time across both PRT widgets (they share the prediction cache).
_FETCH_LOCK = threading.Lock()


def _lead(row, colors):
    """The route as a coloured tag, in PRT's colour (darkened when too light for text)."""
    from screens.Bus import prtboard as board
    rgba = board.badge_color(board.hex_rgba((colors or {}).get(row["rt"]), (0.22, 0.36, 0.43, 1)))
    return {"text": row["name"], "color": "#%02X%02X%02X" % tuple(int(round(c * 255)) for c in rgba[:3])}


def _when(row, now):
    if row["catch"] is None:
        return "too soon"
    return "Leave now" if row["leave"] <= 0 else "%d min" % row["leave"]


def peek_rows(rows, now, colors):
    return [{"lead": _lead(r, colors), "label": r["headsign"], "value": _when(r, now)} for r in rows]


def leave_actions(armed):
    """The Leave chip's peek buttons: a bell (remind me; lit while a reminder is
    set) and Later bus."""
    return [{"id": "remind", "icon": "notifications_active" if armed else "notifications", "primary": bool(armed)},
            {"id": "skip", "icon": "skip_next"}]


def timeline_chip(prd, stops, home_lat, home_lon, now, fetched_at, colors=None, **opts):
    """Map cached predictions to a ``timeline`` payload: every departure in the
    next hour at your stops, in its route colour, with the walk to your nearest
    stop shaded (a bus there is too soon to make). Pure, unit-tested."""
    from screens.Bus import prtboard as board

    key = "NEXT HOUR AT YOUR STOPS"
    if fetched_at is None:
        return {"key": key, "value": "--", "tone": "default"}
    rows = board.leave_rows(prd, stops, home_lat, home_lon, now, **opts)
    marks = []
    for r in rows:
        color = _lead(r, colors)["color"]
        for d in r["deps"]:
            mins = (d["t"] - now) / 60.0
            if 0 <= mins <= TIMELINE_MINUTES:
                marks.append({"at": round(mins, 1), "label": d.get("tag") or r["rt"], "color": color})
    walks = [r["walk"] for r in rows if r["walk"] is not None]
    fresh = now - fetched_at <= LIVE_MAX_AGE
    out = {"key": key, "range": [0, TIMELINE_MINUTES], "ticks": 4, "marks": marks,
           "tone": "good" if fresh else "default", "empty": "No buses in the next hour",
           "rows": peek_rows(rows, now, colors)}
    if walks and marks:
        out["shade"], out["note"] = min(walks), "shaded: your walk"
    return out


def bus_pattern(row, vehicles, patterns):
    """The shape the bus you'd catch is driving (its own branch when it reports
    one), else the longest shape serving your stop that way."""
    from screens.Bus import prtboard as board
    vid = (row.get("catch") or {}).get("vid")
    for v in vehicles or []:
        if vid and str(v.get("vid", "")) == str(vid):
            for p in patterns or []:
                if str(p["pid"]) == str(v.get("pid")) and any(s[2] == row["stop_id"] for s in p["stops"]):
                    return p
    return board.pick_pattern(patterns or [], row["dir"], row["stop_id"])


def stops_away_for(row, vehicles, patterns, passed=None):
    """How many stops the bus you'd catch is from yours, None without a live fix,
    or *passed* when it is already past your stop."""
    from screens.Bus import prtboard as board
    if not row or not row.get("catch") or vehicles is None or not patterns:
        return None
    pos = board.vehicle(vehicles, row["catch"].get("vid"))
    return board.stops_away(bus_pattern(row, vehicles, patterns), row["stop_id"], *pos, passed=passed) \
        if pos else None


def track_for(row, vehicles, patterns):
    """The panel's stop track for the bus you'd catch, or None without a live fix.
    Shows up to 6 stops before yours; the bus sits between the last it passed
    and the next."""
    away = stops_away_for(row, vehicles, patterns)
    if away is None:
        return None
    shown = min(away, 6)
    if away == 0:
        left = "Bus is at your stop"
    else:
        left = "Bus is 1 stop away" if away == 1 else "Bus is %d stops away" % away
    return {"stops": max(2, shown + 1), "at": 0.0 if away > 6 else (shown - away + 0.5 if away else 1.0),
            "left": left, "right": "Your stop"}


def panel_chip(prd, stops, home_lat, home_lon, now, fetched_at, colors=None,
               vehicles=None, patterns=None, **opts):
    """Map cached predictions (and, when fetched, live buses) to a ``panel``
    payload: minutes until you leave for the next bus you can make, where that
    bus is, then the next other routes. Pure, unit-tested."""
    from screens.Bus import prtboard as board

    key = "PRT - LEAVE IN"
    if fetched_at is None:
        return {"key": key, "title": "Waiting for PRT", "tone": "default"}
    rows = board.leave_rows(prd, stops, home_lat, home_lon, now, **opts)
    first = next((r for r in rows if r["catch"] is not None), None)
    others = [r for r in rows if r is not first][:3]
    out = {"key": key, "tone": "default", "rows": [
        {"lead": _lead(r, colors), "label": r["headsign"], "value": _when(r, now),
         "sub": "leave in" if r["catch"] is not None and r["leave"] > 0 else ""} for r in others]}
    if now - fetched_at <= LIVE_MAX_AGE:
        out["badge"] = {"text": "Live", "tone": "good"}
    if first is None:
        out["title"] = "No buses you can make soon"
        return out
    leave, dep = max(0, first["leave"]), first["catch"]
    bits = ["%d min walk" % first["walk"] if first["walk"] is not None else "walk unknown"]
    if dep.get("delayed"):
        bits.append("delayed")
    if dep.get("load"):
        bits.append("bus " + dep["load"].lower())
    out.update(tone="warn" if dep.get("delayed") else "good", hero="Go" if leave == 0 else str(leave),
               hero_unit="" if leave == 0 else "min", lead=_lead(first, colors), title=first["headsign"],
               subtitle=" - ".join(bits))
    if isinstance(patterns, dict):                  # every route's shapes
        patterns = patterns.get(first["rt"])
    track = track_for(first, vehicles, patterns)
    if track:
        out["track"] = track
    return out


def departures_chip(prd, stops, home_lat, home_lon, now, fetched_at, colors=None, remind=None, **opts):
    """Map cached predictions to a ``stat`` payload. Pure, unit-tested.

    The chip says when to leave for the next bus you can make: the route as a
    lead tag, its destination as the value and the minutes in a ring that fills
    as leaving time nears. Its rows (the long-press peek) list every route;
    with *remind* (whether a reminder is set: True/False) the peek also has the
    bell and Later bus buttons.
    """
    from screens.Bus import prtboard as board

    if fetched_at is None:
        return {"key": "PRT", "value": "--", "tone": "default"}
    rows = board.leave_rows(prd, stops, home_lat, home_lon, now, **opts)
    peek = peek_rows(rows, now, colors)
    extra = {"actions": leave_actions(remind)} if remind is not None else {}
    for row in rows:
        if row["catch"] is None:
            continue
        fresh = now - fetched_at <= LIVE_MAX_AGE
        tone = "warn" if row["catch"]["delayed"] else ("good" if fresh else "default")
        leave = max(0, row["leave"])
        frac = 1.0 if leave == 0 else max(0.04, min(1.0, 1 - leave / RING_WINDOW))
        return dict({"key": "LEAVE NOW" if leave == 0 else "LEAVE IN", "value": row["headsign"], "tone": tone,
                     "lead": _lead(row, colors), "ring": {"frac": frac, "text": "Go" if leave == 0 else str(leave)},
                     "rows": peek}, **extra)
    return dict({"key": "PRT", "value": "No buses soon", "tone": "default", "rows": peek}, **extra)


def should_fetch(cache_age, hour):
    """Whether the chip may fetch now. Pure, unit-tested."""
    if QUIET_HOURS[0] <= hour < QUIET_HOURS[1]:
        return False
    return cache_age >= REFRESH


def _settings():
    from screens.Bus.prtapi import settings
    return settings(CONFIG)


def context(all_directions=False):
    """Everything a PRT widget draws from, read from the caches (no network):
    ``prd``, ``ts`` (when predictions were fetched, or None), ``stops`` (stop id ->
    lat/lon), ``lat``/``lon`` (home), ``now``, ``colors``, ``vehicles`` (fresh
    positions or None), ``patterns`` (route -> shapes), ``routes``, ``opts`` (for
    ``leave_rows``: direction, branch tagger, skipped buses) and ``rows_fn``.
    *all_directions* ignores the preferred direction (the reminder, the pair)."""
    from screens.Bus import prtboard as board
    from screens.Bus.leave import LEAVE
    from screens.Bus.prtapi import CLIENT, patterns_by_route, stop_index
    _key, routes, stops, lat, lon = _settings()
    entry = CLIENT.cached_predictions(routes, stops) or {}
    static = CLIENT.cached_static()
    vehicles = CLIENT.cached_vehicles(routes, VEHICLE_MAX_AGE)
    patterns = patterns_by_route(static)
    variants = board.parse_variants(CONFIG.get("prt", "variants", ""), routes)
    now = time.time()
    directions = None if all_directions else \
        board.directions_for(CONFIG.get("prt", "direction", ""), time.localtime(now).tm_hour)
    ctx = {"prd": entry.get("prd"), "ts": entry.get("ts"), "stops": stop_index(static), "lat": lat, "lon": lon,
           "now": now, "colors": static.get("colors"), "vehicles": vehicles, "patterns": patterns,
           "routes": routes, "has_variants": bool(variants),
           "opts": {"directions": directions, "skip": LEAVE.skips(),
                    "tagger": board.make_tagger(variants, patterns, vehicles) if variants else None}}
    ctx["rows_fn"] = lambda: board.leave_rows(ctx["prd"], ctx["stops"], lat, lon, now, **ctx["opts"])
    return ctx


def refresh_predictions(vehicles=None):
    """Fetch predictions now (and bus positions when *vehicles*, or when branches
    are named), unless another fetch is running. Blocking: call off the main thread."""
    from screens.Bus import prtboard as board
    from screens.Bus.prtapi import CLIENT
    if not _FETCH_LOCK.acquire(blocking=False):
        return False
    try:
        key, routes, stops, _lat, _lon = _settings()
        if not key or not stops:
            return False
        CLIENT.ensure_static(key, routes)
        CLIENT.fetch_predictions(key, routes, stops)
        if vehicles is None:
            vehicles = bool(board.parse_variants(CONFIG.get("prt", "variants", ""), routes))
        if vehicles and routes:
            CLIENT.fetch_vehicles(key, routes)
        return True
    except Exception as e:
        PIHOME_LOGGER.warn(f"PRT widget: refresh failed: {e}")
        return False
    finally:
        _FETCH_LOCK.release()


def refresh_vehicles():
    from screens.Bus.prtapi import CLIENT
    if not _FETCH_LOCK.acquire(blocking=False):
        return False
    try:
        key, routes, _stops, _lat, _lon = _settings()
        if key and routes:
            CLIENT.fetch_vehicles(key, routes)
        return True
    except Exception as e:
        PIHOME_LOGGER.warn(f"PRT widget: bus positions failed: {e}")
        return False
    finally:
        _FETCH_LOCK.release()


class DeparturesWidget(HomeWidgetProvider):
    """The Leave chip, and the base of every PRT Home widget: subclasses swap
    ``payload()`` and set ``live`` when they show where buses are."""

    live = False

    def __init__(self):
        self._tick = None

    @staticmethod
    def _settings():
        return _settings()

    def status(self):
        key, _routes, stops, _lat, _lon = self._settings()
        return STATUS_OK if key and stops else STATUS_NEEDS_SETUP

    def payload(self, ctx):
        from screens.Bus.leave import LEAVE
        rows = ctx["rows_fn"]()
        first = next((r for r in rows if r["catch"] is not None), None)
        return departures_chip(ctx["prd"], ctx["stops"], ctx["lat"], ctx["lon"], ctx["now"], ctx["ts"],
                               ctx["colors"], remind=LEAVE.is_armed_for(first), **ctx["opts"])

    def snapshot(self):
        return self.payload(context())

    def sample(self):
        return {"key": "LEAVE IN", "value": "Lawrenceville", "tone": "good",
                "lead": {"text": "87", "color": "#FB67B1"}, "ring": {"frac": 0.73, "text": "4"}}

    # ── Peek buttons: remind me, later bus ──

    def _first_row(self):
        rows = context()["rows_fn"]()
        return next((r for r in rows if r["catch"] is not None), None)

    def on_action(self, action_id):
        from screens.Bus.leave import LEAVE
        row = self._first_row()
        if action_id == "remind":
            if LEAVE.is_armed_for(row):
                LEAVE.cancel()
                self._toast("Reminder off")
            elif LEAVE.arm(row):
                self._toast("I'll tell you when to leave for the %s" % row["name"])
        elif action_id == "skip":
            LEAVE.skip(row)
        else:
            return False
        self.publish()
        return True

    @staticmethod
    def _toast(text):
        from util.helpers import toast
        toast(text, "info", 3, icon="directions_bus")

    # ── Visibility and fetching ──

    def on_visible(self):
        from screens.Bus.leave import LEAVE
        LEAVE.add_listener(self.publish)
        if self._tick is None:
            from kivy.clock import Clock
            self._tick = Clock.schedule_interval(lambda dt: self._on_tick(), TICK_SECONDS)
        self._on_tick()

    def on_hidden(self):
        from screens.Bus.leave import LEAVE
        LEAVE.remove_listener(self.publish)
        if self._tick is not None:
            self._tick.cancel()
            self._tick = None

    def _on_tick(self):
        self.publish()
        if _FETCH_LOCK.locked() or self.status() != STATUS_OK:
            return
        from screens.Bus import prtboard as board
        from screens.Bus.prtapi import CLIENT
        _key, routes, stops, _lat, _lon = self._settings()
        entry = CLIENT.cached_predictions(routes, stops) or {}
        hour = time.localtime().tm_hour
        if should_fetch(time.time() - entry.get("ts", 0), hour):
            threading.Thread(target=self._fetch, args=(self.live or None,), daemon=True, name="prt-widget").start()
        elif self.live and not (QUIET_HOURS[0] <= hour < QUIET_HOURS[1]) \
                and CLIENT.vehicles_age(routes) >= VEHICLE_REFRESH:
            threading.Thread(target=self._fetch_live, daemon=True, name="prt-live").start()
        self._extra_fetch(hour)

    def _extra_fetch(self, hour):
        """Subclasses fetching something more (notices)."""

    def _fetch(self, vehicles=None):
        refresh_predictions(vehicles)
        self.publish()

    def _fetch_live(self):
        refresh_vehicles()
        self.publish()
