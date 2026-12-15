"""PRT BusTime v3 client with a shared on-disk cache.

The screen and the Home chip both read through here, so a fetch by one is free
for the other. Kivy-free: every ``fetch_*`` call blocks, so call it from a
background thread.

Cache files (under ``cache/``, gitignored):
  * prt_predictions.json - the last getpredictions answer, refreshed each minute
  * prt_static.json      - route names/colours and route shapes, kept a week
  * prt_bulletins.json   - service bulletins, kept ten minutes
  * prt_vehicles.json    - live bus positions for every route, kept by its readers
"""

import json
import os
import threading
import time

from screens.Bus import prtboard

BASE = "https://realtime.portauthority.org/bustime/api/v3/"
FEED = "Port Authority Bus"
PREDICTIONS_CACHE = "cache/prt_predictions.json"
STATIC_CACHE = "cache/prt_static.json"
BULLETINS_CACHE = "cache/prt_bulletins.json"
VEHICLES_CACHE = "cache/prt_vehicles.json"
SHAPE_KEEP = 30 * 24 * 3600  # a branch's shape not seen running for a month is dropped
STATIC_TTL = 7 * 24 * 3600
PARTIAL_TTL = 3600           # a route missing a direction's shape is retried hourly
DIRECTIONS = ("INBOUND", "OUTBOUND")
BULLETIN_TTL = 10 * 60

# Answers that only mean "nothing right now", not a failure.
_QUIET = ("no data found", "no service scheduled", "no arrival times", "no active")


class PrtError(Exception):
    pass


def settings(config):
    """(api_key, routes, stops, home_lat, home_lon) from base.ini.
    Home falls back to the Weather location when PRT has none of its own."""
    def split(v):
        return [x.strip() for x in str(v or "").split(",") if x.strip()]

    def num(section, key):
        try:
            return float(str(config.get(section, key, "")).strip())
        except (TypeError, ValueError):
            return 0.0
    lat, lon = num("prt", "home_lat"), num("prt", "home_lon")
    if not (lat and lon):
        lat, lon = num("weather", "latitude"), num("weather", "longitude")
    return (str(config.get("prt", "api_key", "")).strip(), split(config.get("prt", "routes", "")),
            split(config.get("prt", "stops", "")), lat, lon)


def read_json(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


class PrtClient:
    def __init__(self):
        self._lock = threading.Lock()

    def _get(self, key, endpoint, **params):
        import requests
        params.update(key=key, format="json", rtpidatafeed=FEED)
        try:
            r = requests.get(BASE + endpoint, params=params, timeout=12)
            body = r.json().get("bustime-response", {})
        except Exception as exc:                     # network, JSON, anything
            raise PrtError("Offline") from exc
        errors = body.get("error") or []
        if errors and not any(k for k in body if k != "error"):
            msg = str(errors[0].get("msg", ""))
            if not any(q in msg.lower() for q in _QUIET):
                raise PrtError(msg or "PRT error")
        return body

    # ── Predictions ──

    def fetch_predictions(self, key, routes, stops):
        """Fetch and cache predictions. Returns the cache entry {ts, prd, routes, stops}."""
        prd = []
        # BusTime takes at most 10 stops per call
        for i in range(0, max(1, len(stops)), 10):
            chunk = stops[i:i + 10]
            params = {"stpid": ",".join(chunk)}
            if routes:
                params["rt"] = ",".join(routes[:10])
            prd.extend(self._get(key, "getpredictions", **params).get("prd") or [])
        entry = {"ts": time.time(), "prd": prd, "routes": routes, "stops": stops}
        with self._lock:
            write_json(PREDICTIONS_CACHE, entry)
        return entry

    @staticmethod
    def cached_predictions(routes, stops):
        entry = read_json(PREDICTIONS_CACHE)
        if not entry or entry.get("routes") != routes or entry.get("stops") != stops:
            return None
        return entry

    # ── Static: route names, colours, shapes ──

    @staticmethod
    def cached_static():
        static = read_json(STATIC_CACHE) or {}
        for k in ("names", "colors", "patterns", "stops", "ts"):
            static.setdefault(k, {})
        return static

    def ensure_static(self, key, routes, force=False):
        """Route names/colours and each route's shapes, fetched once a week."""
        static = self.cached_static()
        now = time.time()
        changed = False
        if force or now - static["ts"].get("routes", 0) > STATIC_TTL or \
                any(rt not in static["names"] for rt in routes):
            try:
                for r in self._get(key, "getroutes").get("routes") or []:
                    static["names"][r.get("rt")] = r.get("rtnm", "")
                    static["colors"][r.get("rt")] = r.get("rtclr", "")
                static["ts"]["routes"] = now
                changed = True
            except PrtError:
                pass
        for rt in routes:
            # Every stop's location, both directions (getpatterns only returns
            # the shapes running right now, so it can't be relied on for this).
            if force or rt not in static["stops"] or now - static["ts"].get("st:" + rt, 0) > STATIC_TTL:
                try:
                    stops = {}
                    for d in DIRECTIONS:
                        for st in self._get(key, "getstops", rt=rt, dir=d).get("stops") or []:
                            stops[str(st.get("stpid"))] = [round(float(st["lat"]), 6), round(float(st["lon"]), 6)]
                    static["stops"][rt] = stops
                    static["ts"]["st:" + rt] = now
                    changed = True
                except (PrtError, KeyError, TypeError, ValueError):
                    pass
            have = static["patterns"].get(rt, [])
            complete = {p["dir"] for p in have} >= set(DIRECTIONS)
            named = all(len(p["stops"][0]) > 3 for p in have if p.get("stops"))
            ttl = STATIC_TTL if complete else PARTIAL_TTL
            if not force and have and named and now - static["ts"].get("pt:" + rt, 0) < ttl:
                continue
            try:
                pats = prtboard.parse_patterns(self._get(key, "getpatterns", rt=rt).get("ptr"))
            except PrtError:
                continue
            fresh = [{"pid": p["pid"], "dir": p["dir"], "seen": now,
                      "points": [[round(a, 6), round(b, 6)] for a, b in p["points"]],
                      "stops": [[round(x[0], 6), round(x[1], 6), x[2], prtboard.ascii_text(x[3])]
                                for x in p["stops"]]}
                     for p in pats]
            # getpatterns only returns the shapes running now: keep the others
            # (a direction, or a branch like the 87's, not running) for a month
            fresh_pids = {p["pid"] for p in fresh}
            static["patterns"][rt] = fresh + [p for p in have if p["pid"] not in fresh_pids
                                              and now - p.get("seen", now) < SHAPE_KEEP]
            static["ts"]["pt:" + rt] = now
            changed = True
        if changed:
            with self._lock:
                write_json(STATIC_CACHE, static)
        return static

    # ── Bulletins and vehicles ──

    def bulletins(self, key, routes):
        entry = read_json(BULLETINS_CACHE)
        if entry and entry.get("routes") == routes and time.time() - entry.get("ts", 0) < BULLETIN_TTL:
            return entry["sb"]
        sb = self._get(key, "getservicebulletins", rt=",".join(routes[:10])).get("sb") or []
        with self._lock:
            write_json(BULLETINS_CACHE, {"ts": time.time(), "routes": routes, "sb": sb})
        return sb

    def vehicles(self, key, rt):
        return self._get(key, "getvehicles", rt=rt).get("vehicle") or []

    def fetch_vehicles(self, key, routes):
        """Every bus on *routes* (one call, up to 10 routes), cached for the Home
        widgets and the screen. Returns the cache entry {ts, routes, vehicle}."""
        veh = self._get(key, "getvehicles", rt=",".join(routes[:10])).get("vehicle") or [] if routes else []
        entry = {"ts": time.time(), "routes": routes, "vehicle": veh}
        with self._lock:
            write_json(VEHICLES_CACHE, entry)
        return entry

    @staticmethod
    def cached_vehicles(routes, max_age):
        """Cached buses no older than *max_age* seconds, or None."""
        entry = read_json(VEHICLES_CACHE)
        if not entry or entry.get("routes") != routes or time.time() - entry.get("ts", 0) > max_age:
            return None
        return entry.get("vehicle") or []

    @staticmethod
    def vehicles_age(routes):
        entry = read_json(VEHICLES_CACHE)
        if not entry or entry.get("routes") != routes:
            return float("inf")
        return time.time() - entry.get("ts", 0)


def patterns_for(static, rt):
    """Cached shapes for a route in prtboard.parse_patterns form."""
    return [{"pid": p["pid"], "dir": p["dir"], "points": [tuple(x) for x in p["points"]],
             "stops": [(s[0], s[1], s[2], s[3] if len(s) > 3 else "") for s in p["stops"]]}
            for p in static.get("patterns", {}).get(rt, [])]


def patterns_by_route(static):
    return {rt: patterns_for(static, rt) for rt in static.get("patterns", {})}


def stop_index(static):
    """stop id -> (lat, lon), from the stop lists and the route shapes."""
    out = {}
    for rt in static.get("patterns", {}):
        out.update(prtboard.stop_locations(patterns_for(static, rt)))
    for stops in static.get("stops", {}).values():
        for sid, ll in stops.items():
            out.setdefault(sid, (ll[0], ll[1]))
    return out


CLIENT = PrtClient()
