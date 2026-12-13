"""Pure departure-board logic shared by the Transit screen and its Home widget.

Kivy-free so it can be unit tested headlessly. Works on the raw
``/v4/public/nearby_routes`` route list, which can contain the same route several
times (once per nearby stop).
"""

import math


def stop_distance(stop, home_lat, home_lon):
    """Meters from home to a stop dict, or inf if unknown."""
    lat, lon = stop.get("stop_lat"), stop.get("stop_lon")
    if lat is None or lon is None or not home_lat or not home_lon:
        return float("inf")
    mlat = math.radians((home_lat + lat) / 2.0)
    dx = math.radians(lon - home_lon) * math.cos(mlat) * 6371000.0
    dy = math.radians(lat - home_lat) * 6371000.0
    return math.hypot(dx, dy)


def headsign(mi, route):
    """Destination headsign for a direction, falling back gracefully."""
    for itin in mi.get("itineraries", []):
        for key in ("merged_headsign", "headsign", "direction_headsign"):
            val = itin.get(key)
            if val:
                return val
    return route.get("route_long_name") or "Direction {}".format(mi.get("direction_id", 0))


def collect_departures(mi):
    """Upcoming departures for a direction, gathered from BOTH the merged-level
    schedule_items and each itinerary's schedule_items (a realtime trip can
    appear in one but not the other). Sorted ``[{"t": epoch, "rt": bool}]``."""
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
            # Prefer the realtime flag if any source marks this time realtime.
            by_time[t] = by_time.get(t, False) or bool(it.get("is_real_time"))
    return [{"t": t, "rt": rt} for t, rt in sorted(by_time.items())]


def grouped_directions(routes, home_lat, home_lon, now):
    """Collapse the route list into one entry per (route, direction), merge their
    departures (dropping ones more than a minute gone) and sort by distance from
    home, nearest stop first."""
    groups = {}
    for route in routes or []:
        rid = route.get("global_route_id")
        for mi in route.get("merged_itineraries", []):
            d = mi.get("direction_id", 0)
            g = groups.get((rid, d))
            if g is None:
                g = {"route": route, "direction_id": d,
                     "headsign": headsign(mi, route),
                     "stop_name": "", "stop_dist": float("inf"), "deps": {}}
                groups[(rid, d)] = g
            for dep in collect_departures(mi):
                g["deps"][dep["t"]] = g["deps"].get(dep["t"], False) or dep["rt"]
            cs = mi.get("closest_stop") or {}
            dist = stop_distance(cs, home_lat, home_lon)
            if dist < g["stop_dist"]:
                g["stop_dist"] = dist
                g["stop_name"] = cs.get("stop_name", g["stop_name"])
    result = []
    for g in groups.values():
        g["departures"] = [{"t": t, "rt": rt} for t, rt in sorted(g["deps"].items())
                           if t >= now - 60]
        result.append(g)
    result.sort(key=lambda g: g["stop_dist"])
    return result


def countdown_text(departures, now):
    """'4, 19~ min' for the next three departures; '~' marks scheduled times."""
    deps = departures[:3]
    if not deps:
        return "--"
    parts = []
    for d in deps:
        m = max(0, int((d["t"] - now) // 60))
        parts.append(str(m) + ("" if d["rt"] else "~"))
    return ", ".join(parts) + " min"


# ── Leave-by board (the redesigned screen) ─────────────────────────────────────
#
# Walking time is estimated from the straight-line distance to the stop, padded
# for streets, at an average walking pace. Rows are sorted by when you would need
# to leave home to make the bus, not by when the bus comes.

WALK_DETOUR = 1.25          # streets are longer than a straight line
WALK_M_PER_MIN = 80.0       # about 4.8 km/h
STATUS_LIVE, STATUS_LATE, STATUS_EARLY, STATUS_SCHEDULED = "live", "late", "early", "scheduled"


def ascii_text(text):
    """Nunito only has basic Latin: fold accents (Cote-des-Neiges) and drop the rest."""
    import unicodedata
    s = unicodedata.normalize("NFKD", str(text or ""))
    s = s.replace("’", "'").replace("–", "-").replace("—", "-")
    return "".join(c for c in s if ord(c) < 128 and not unicodedata.combining(c)).strip()


def destination(sign):
    """'Outbound to VA Hospital' -> 'VA Hospital': the row already says where it goes."""
    s = ascii_text(sign)
    low = s.lower()
    for prefix in ("outbound to ", "inbound to ", "to "):
        if low.startswith(prefix) and len(s) > len(prefix):
            return s[len(prefix):]
    return s


def walk_minutes(distance_m):
    """Minutes to walk to a stop that far away (at least 1), or None if unknown."""
    if distance_m is None or distance_m == float("inf"):
        return None
    return max(1, int(math.ceil(distance_m * WALK_DETOUR / WALK_M_PER_MIN)))


def stop_departures(mi):
    """Departures for one direction at one stop, with how late each live one is.
    ``[{"t", "rt", "late", "last"}]`` sorted by time; ``late`` is in whole minutes
    (negative = early) and 0 for scheduled times."""
    sources = [mi.get("schedule_items", [])]
    for itin in mi.get("itineraries", []):
        sources.append(itin.get("schedule_items", []))
    by_time = {}
    for items in sources:
        for it in items:
            if it.get("is_cancelled") or not it.get("departure_time"):
                continue
            t = int(it["departure_time"])
            rt = bool(it.get("is_real_time"))
            sched = it.get("scheduled_departure_time")
            late = int(round((t - int(sched)) / 60.0)) if rt and sched else 0
            prev = by_time.get(t)
            if prev is None or (rt and not prev["rt"]):
                by_time[t] = {"t": t, "rt": rt, "late": late, "last": bool(it.get("is_last"))}
            elif it.get("is_last"):
                prev["last"] = True
    return [by_time[t] for t in sorted(by_time)]


def departure_status(dep):
    """(kind, text) for a departure: live on time, N min late/early, or scheduled."""
    if not dep.get("rt"):
        return STATUS_SCHEDULED, "Scheduled"
    late = dep.get("late", 0)
    if late >= 2:
        return STATUS_LATE, "%d min late" % late
    if late <= -2:
        return STATUS_EARLY, "%d min early" % -late
    return STATUS_LIVE, "On time"


def minutes_until(t, now):
    return int((t - now) // 60)


def leave_rows(routes, home_lat, home_lon, now, max_walk=None):
    """One row per (route, direction), at the stop you can catch a bus from
    soonest (route entries repeat once per nearby stop), sorted by when to leave.

    Each row: route, name, headsign, direction_id, stop (name, lat, lon), walk
    (minutes), deps (upcoming, see ``stop_departures``), catch (the first one you
    can still walk to, or None), leave (minutes until you must go, or None) and
    alerts. Rows with nothing upcoming, or a stop more than ``max_walk`` minutes
    away, are dropped; rows you can't make sort last.
    """
    best = {}
    for route in routes or []:
        rid = route.get("global_route_id")
        for mi in route.get("merged_itineraries", []):
            cs = mi.get("closest_stop") or {}
            walk = walk_minutes(stop_distance(cs, home_lat, home_lon))
            if max_walk and walk is not None and walk > max_walk:
                continue
            deps = [d for d in stop_departures(mi) if d["t"] >= now - 60]
            if not deps:
                continue
            catch, leave = None, None
            for d in deps:
                mins = minutes_until(d["t"], now)
                if walk is None or mins >= walk:
                    catch, leave = d, mins - (walk or 0)
                    break
            row = {"route": route, "rid": rid,
                   "name": ascii_text(route.get("route_short_name")) or "?",
                   "headsign": destination(headsign(mi, route)),
                   "direction_id": mi.get("direction_id", 0),
                   "stop": ascii_text(cs.get("stop_name")),
                   "stop_lat": cs.get("stop_lat"), "stop_lon": cs.get("stop_lon"),
                   "walk": walk, "deps": deps, "catch": catch, "leave": leave,
                   "alerts": route_alerts(route)}
            key = (rid, row["direction_id"])
            if key not in best or _row_rank(row) < _row_rank(best[key]):
                best[key] = row
    return sorted(best.values(), key=_row_rank)


def _row_rank(row):
    if row["catch"] is None:
        return (1, 0, row["deps"][0]["t"])
    return (0, row["leave"], row["catch"]["t"])


def later_text(row, now, count=2):
    """'43, 77 min' for the buses after the one to catch, or ''."""
    after = [d for d in row["deps"] if row["catch"] is None or d["t"] > row["catch"]["t"]]
    mins = [str(minutes_until(d["t"], now)) for d in after[:count]]
    return ", ".join(mins) + " min" if mins else ""


# ── Service alerts ─────────────────────────────────────────────────────────────

_EFFECT_TAGS = {
    "DETOUR": "DETOUR", "NO_SERVICE": "NO SERVICE", "REDUCED_SERVICE": "REDUCED SERVICE",
    "SIGNIFICANT_DELAYS": "DELAYS", "STOP_MOVED": "STOP MOVED", "ADDITIONAL_SERVICE": "EXTRA SERVICE",
    "MODIFIED_SERVICE": "CHANGED SERVICE",
}


def route_alerts(route):
    """A route's service alerts, cleaned up for display: tag, serious, title, text, posted."""
    out = []
    for a in route.get("alerts") or []:
        effect = str(a.get("effect") or "")
        title = ascii_text(a.get("title")) or "Service alert"
        lines = [ascii_text(x) for x in str(a.get("description") or "").splitlines()]
        lines = [x for x in lines if x and x != title]
        joined = []
        for x in lines:                 # "IB:" then "4:34p - 5:23p" -> one line
            if joined and joined[-1].endswith(":"):
                joined[-1] += " " + x
            else:
                joined.append(x)
        lines = joined
        out.append({"tag": _EFFECT_TAGS.get(effect, "NOTICE"),
                    "serious": effect in _EFFECT_TAGS and effect != "ADDITIONAL_SERVICE",
                    "title": title, "text": "\n".join(lines),
                    "posted": a.get("created_at")})
    out.sort(key=lambda x: (not x["serious"], -(x["posted"] or 0)))
    return out


def alerts_summary(row):
    """One line for an alert button: the first serious alert, else a count."""
    alerts = row.get("alerts") or []
    if not alerts:
        return ""
    first = alerts[0]
    if first["serious"]:
        word = first["tag"].capitalize()
        return "%s on the %s: %s" % (word, row["name"], first["title"])
    return "%d service alert%s on the %s" % (len(alerts), "" if len(alerts) == 1 else "s", row["name"])


def posted_text(ts, now):
    """'Posted today', 'Posted yesterday' or 'Posted Dec 11'."""
    import datetime
    if not ts:
        return ""
    d = datetime.date.fromtimestamp(ts)
    today = datetime.date.fromtimestamp(now)
    if d == today:
        return "Posted today"
    if (today - d).days == 1:
        return "Posted yesterday"
    return "Posted " + d.strftime("%b ") + str(d.day)


# ── Route line for the route view ─────────────────────────────────────────────

def nearest_index(points, lat, lon):
    """Index of the polyline point closest to (lat, lon)."""
    best, best_d = 0, float("inf")
    for i, (plat, plon) in enumerate(points):
        d = (plat - lat) ** 2 + ((plon - lon) * math.cos(math.radians(lat))) ** 2
        if d < best_d:
            best, best_d = i, d
    return best


def pick_shape(directions, direction_id, stop_lat, stop_lon):
    """The decoded shape for this direction that passes closest to the stop."""
    cands = [d for d in directions if d.get("direction_id") == direction_id and d.get("points")]
    cands = cands or [d for d in directions if d.get("points")]
    if not cands:
        return None
    if stop_lat is None or stop_lon is None:
        return cands[0]

    def gap(d):
        lat, lon = d["points"][nearest_index(d["points"], stop_lat, stop_lon)]
        return (lat - stop_lat) ** 2 + ((lon - stop_lon) * math.cos(math.radians(stop_lat))) ** 2
    return min(cands, key=gap)


def fit_points(points, width, height, pad):
    """Project (lat, lon) points into a width x height box (y up), keeping the
    aspect ratio. Returns a function mapping (lat, lon) to (x, y)."""
    if not points:
        return lambda lat, lon: (width / 2.0, height / 2.0)
    k = math.cos(math.radians(points[0][0]))
    xs = [p[1] * k for p in points]
    ys = [p[0] for p in points]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    spanx, spany = max(maxx - minx, 1e-9), max(maxy - miny, 1e-9)
    s = min((width - 2 * pad) / spanx, (height - 2 * pad) / spany)
    ox = (width - spanx * s) / 2.0
    oy = (height - spany * s) / 2.0
    return lambda lat, lon: (ox + (lon * k - minx) * s, oy + (lat - miny) * s)
