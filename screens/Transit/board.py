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
