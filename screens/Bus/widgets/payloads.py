"""Payloads for the newer PRT Home widgets. Pure: they take rows from
``prtboard.leave_rows`` (already filtered by direction, tagged by branch and
minus the buses passed on) and cached data, and return what Home draws.
Unit-tested in ``screens/Bus/tests/test_payloads.py``.
"""

import math
import time

from screens.Bus import prtboard as board
from screens.Bus.widgets.departures_widget import (
    LIVE_MAX_AGE, _lead, _when, bus_pattern, peek_rows, stops_away_for)

SEGMENTS = 6                 # the Stops away chip shows the last 6 stops before yours
SEATS = {"Empty": (20, "Plenty of seats"), "Half full": (55, "Some seats"), "Full": (95, "Standing room")}
MAP_BEFORE = 7               # stops shown before yours when the bus isn't on the map
MAP_AFTER = 1                # and after it
MAP_POINTS = 90              # the route line is thinned to this many points


def _first(rows):
    return next((r for r in rows if r["catch"] is not None), None)


def _fresh(now, ts):
    return ts is not None and now - ts <= LIVE_MAX_AGE


def clock(t):
    """'8:12' (no AM/PM: it's always the next hour or so)."""
    lt = time.localtime(t)
    return "%d:%02d" % ((lt.tm_hour % 12) or 12, lt.tm_min)


def route_lead(rt, colors, name=None):
    return _lead({"rt": rt, "name": name or board.ascii_text(rt)}, colors)


def _catchable(row, now):
    """The deps you can still walk to, from the one you'd catch on."""
    if row["catch"] is None:
        return []
    return [d for d in row["deps"] if d["t"] >= row["catch"]["t"]]


def _leave_min(dep, row, now):
    return max(0, board.minutes_until(dep["t"], now) - (row["walk"] or 0))


def _away_text(away):
    if away == 0:
        return "At your stop"
    return "1 stop away" if away == 1 else "%d stops away" % away


# ── Chips ─────────────────────────────────────────────────────────────────────

def stops_chip(rows, now, ts, colors, vehicles, patterns):
    """``segments``: how many stops away the bus you'd catch is. The segments are
    the last 6 stops before yours, lit as the bus passes them."""
    key = "STOPS AWAY"
    if ts is None:
        return {"key": key, "value": "--", "tone": "default"}
    peek = peek_rows(rows, now, colors)
    first = _first(rows)
    if first is None:
        return {"key": key, "value": "No buses soon", "tone": "default", "rows": peek}
    away = stops_away_for(first, vehicles, (patterns or {}).get(first["rt"]))
    out = {"key": key, "lead": _lead(first, colors), "rows": peek, "total": SEGMENTS,
           "tone": "good" if _fresh(now, ts) else "default"}
    if away is None:
        return dict(out, value="Not live yet", done=0)
    return dict(out, value=_away_text(away), done=max(0, SEGMENTS - away), active=0 < away <= SEGMENTS)


def track_chip(rows, now, ts, colors, vehicles, patterns):
    """``track`` (wide): the last 6 stops before yours as dots, the bus you'd catch
    among them, and when to leave. Without a live position it falls back to the
    route and the leave time as text."""
    first = _first(rows) if ts is not None else None
    if ts is None:
        return {"key": "STOPS AWAY", "value": "--", "tone": "default"}
    if first is None:
        return {"key": "STOPS AWAY", "value": "No buses soon", "tone": "default", "rows": peek_rows(rows, now, colors)}
    leave = _when(first, now)
    note = leave if leave in ("Leave now", "too soon") else "Leave in " + leave
    out = {"lead": _lead(first, colors), "note": note, "rows": peek_rows(rows, now, colors),
           "tone": "good" if _fresh(now, ts) else "default"}
    away = stops_away_for(first, vehicles, (patterns or {}).get(first["rt"]))
    if away is None:
        return dict(out, key="STOPS AWAY", value="Not live yet - " + note.lower())
    at = SEGMENTS if away == 0 else (0.0 if away > SEGMENTS else SEGMENTS - away + 0.5)
    key = "AT YOUR STOP" if away == 0 else _away_text(away).upper()
    return dict(out, key=key, value=_away_text(away), track={"stops": SEGMENTS + 1, "at": at})


def notice_chip(sb, routes, colors, fetched_at):
    """``stat``: PRT's service notices for your routes, detours first (amber).
    Hold it to read them all."""
    if fetched_at is None:
        return {"key": "PRT NOTICES", "value": "--", "tone": "default"}
    by = board.bulletins_by_route(sb, routes)
    items = {}
    for rt in routes:
        for a in by.get(rt, []):
            items.setdefault(a["title"], (a, []))[1].append(rt)
    ordered = sorted(items.values(), key=lambda it: not it[0]["serious"])
    if not ordered:
        return {"key": "PRT NOTICES", "value": "No notices", "tone": "good"}
    rows = []
    for a, rts in ordered:
        lead = route_lead(rts[0], colors) if len(rts) == 1 else None
        row = {"label": a["title"], "value": a["tag"].capitalize() if a["serious"] else ""}
        if lead:
            row["lead"] = lead
        rows.append(row)
    a, rts = ordered[0]
    n = len(ordered)
    out = {"key": "PRT NOTICE" if n == 1 else "%d PRT NOTICES" % n, "value": a["title"],
           "tone": "warn" if a["serious"] else "accent", "rows": rows}
    if len(rts) == 1:
        out["lead"] = route_lead(rts[0], colors)
    return out


def next_route_chip(rows, now, ts, colors):
    """``stat``: when to leave for the next three buses on the route you'd catch."""
    if ts is None:
        return {"key": "PRT", "value": "--", "tone": "default"}
    first = _first(rows)
    if first is None:
        return {"key": "PRT", "value": "No buses soon", "tone": "default", "rows": peek_rows(rows, now, colors)}
    deps = _catchable(first, now)[:3]
    mins = [_leave_min(d, first, now) for d in deps]
    value = ", ".join("Go" if m == 0 else str(m) for m in mins) + ("" if mins == [0] else " min")
    peek = [{"lead": route_lead(first["rt"], colors, d.get("tag") or first["rt"]),
             "label": board.nice_name(d.get("des")) or first["headsign"],
             "value": "Leave now" if m == 0 else "Leave in %d" % m} for d, m in zip(deps, mins)]
    return {"key": "LEAVE FOR THE %s" % first["rt"], "value": value, "rows": peek,
            "tone": "good" if _fresh(now, ts) else "default"}


def seats_chip(rows, now, ts, colors):
    """``progress``: how full the bus you'd catch is (PRT's passenger load)."""
    if ts is None:
        return {"key": "SEATS", "percent": 0, "caption": "--", "tone": "default"}
    first = _first(rows)
    peek = [{"lead": _lead(r, colors), "label": r["headsign"],
             "value": SEATS.get((r["catch"] or {}).get("load"), (0, "-"))[1] if r["catch"] else _when(r, now)}
            for r in rows]
    if first is None:
        return {"key": "SEATS", "percent": 0, "caption": "No buses soon", "tone": "default", "rows": peek}
    pct, caption = SEATS.get(first["catch"].get("load"), (0, "No seat count"))
    tone = "warn" if pct >= 90 else ("good" if pct else "default")
    return {"key": "SEATS ON THE %s" % first["name"], "percent": pct, "caption": caption, "tone": tone,
            "rows": peek}


# ── Panels ────────────────────────────────────────────────────────────────────

def leaveby_panel(rows, now, ts, colors, armed=False):
    """``panel``: the clock time to leave (easier to glance at while getting
    ready), the bus, two backups, and Remind me / Later bus buttons."""
    key = "PRT - LEAVE BY"
    if ts is None:
        return {"key": key, "title": "Waiting for PRT", "tone": "default"}
    first = _first(rows)
    out = {"key": key, "tone": "good"}
    if _fresh(now, ts):
        out["badge"] = {"text": "Live", "tone": "good"}
    if first is None:
        return dict(out, title="No buses you can make soon", tone="default")
    dep = first["catch"]
    walk = first["walk"] or 0
    bits = ["Bus %s" % clock(dep["t"]), "%d min walk" % walk if first["walk"] is not None else ""]
    if dep.get("delayed"):
        bits.append("delayed")
    backups = []
    for d in _catchable(first, now)[1:2]:
        backups.append((d["t"] - walk * 60, {"lead": route_lead(first["rt"], colors, d.get("tag") or first["rt"]),
                                             "label": first["headsign"] + ", next"}))
    for r in rows:
        if r is not first and r["catch"] is not None:
            backups.append((r["catch"]["t"] - (r["walk"] or 0) * 60,
                            {"lead": _lead(r, colors), "label": r["headsign"]}))
    backups.sort(key=lambda b: b[0])
    out.update(hero=clock(dep["t"] - walk * 60), lead=_lead(first, colors), title=first["headsign"],
               subtitle=", ".join(b for b in bits if b), tone="warn" if dep.get("delayed") else "good",
               rows=[dict(row, value="Leave %s" % clock(t)) for t, row in backups[:2]],
               actions=[{"id": "remind", "icon": "notifications_active" if armed else "notifications",
                         "label": "Reminder on" if armed else "Remind me", "primary": not armed},
                        {"id": "skip", "icon": "arrow_forward", "label": "Later bus"}])
    return out


def _nearest(points, lat, lon):
    k = math.cos(math.radians(lat))
    return min(range(len(points)), key=lambda i: (points[i][0] - lat) ** 2 + ((points[i][1] - lon) * k) ** 2)


def route_map(pattern, stop_id, bus, others, color, tag):
    """The panel ``map`` for one trip: the stretch of route from the bus (or a
    few stops back) to just past your stop. *bus* and *others* are (lat, lon)
    or None. Coordinates are flat (x east, y north). None if the stop isn't on
    the shape."""
    points = pattern["points"] if pattern else []
    if len(points) < 2:
        return None
    stops = [(_nearest(points, s[0], s[1]), s) for s in pattern["stops"]]
    mine = [i for i, s in stops if s[2] == stop_id]
    if not mine:
        return None
    target = mine[0]
    before = [i for i, _s in stops if i < target]
    after = [i for i, _s in stops if i > target]
    start = before[-MAP_BEFORE] if len(before) >= MAP_BEFORE else (before[0] if before else 0)
    bus_i = _nearest(points, *bus) if bus else None
    if bus_i is not None and bus_i <= target:
        start = min(start, bus_i)
    end = after[MAP_AFTER - 1] if len(after) >= MAP_AFTER else len(points) - 1
    seg = points[max(0, start - 2):end + 1]
    k = math.cos(math.radians(seg[0][0]))

    def xy(lat, lon):
        return [round(lon * k, 6), round(lat, 6)]
    step = max(1, int(math.ceil(len(seg) / float(MAP_POINTS))))
    line = [xy(*p) for p in seg[::step]]
    if seg[-1] != seg[::step][-1]:
        line.append(xy(*seg[-1]))
    near = before[-MAP_BEFORE] if len(before) >= MAP_BEFORE else start      # mark only the last few stops
    marks = [{"at": xy(s[0], s[1]), "kind": "stop"} for i, s in stops if max(start, near) <= i < target]
    marks.append({"at": xy(*points[target]), "kind": "place", "label": "You"})
    lo_x, hi_x = min(p[0] for p in line), max(p[0] for p in line)
    lo_y, hi_y = min(p[1] for p in line), max(p[1] for p in line)
    for o in others or []:
        x, y = xy(*o)
        if lo_x <= x <= hi_x and lo_y <= y <= hi_y:
            marks.append({"at": [x, y], "kind": "vehicle", "color": color, "dim": True})
    if bus and bus_i is not None and bus_i <= target:
        marks.append({"at": xy(*bus), "kind": "vehicle", "color": color, "label": tag})
    return {"lines": [{"points": line, "color": color}], "marks": marks}


def map_panel(rows, now, ts, colors, vehicles, patterns):
    """``panel`` with a ``map``: where the bus you'd catch is on its route, your
    stop, and how long until you leave."""
    key = "PRT - YOUR BUS"
    if ts is None:
        return {"key": key, "title": "Waiting for PRT", "tone": "default"}
    first = _first(rows)
    out = {"key": key, "tone": "good"}
    if _fresh(now, ts):
        out["badge"] = {"text": "Live", "tone": "good"}
    if first is None:
        return dict(out, title="No buses you can make soon", tone="default")
    pats = (patterns or {}).get(first["rt"]) or []
    pattern = bus_pattern(first, vehicles, pats)
    lead = _lead(first, colors)
    vid = first["catch"].get("vid")
    bus = board.vehicle(vehicles, vid) if vehicles is not None else None
    others = [(la, lo) for la, lo, _h, v in board.vehicles_for(vehicles, first["dir"]) if v != vid] \
        if vehicles is not None else []
    away = stops_away_for(first, vehicles, pats)
    leave = max(0, first["leave"])
    later = _catchable(first, now)[1:2]
    bits = [_away_text(away) if away is not None else "No live position yet"]
    if later:
        bits.append("next in %d" % _leave_min(later[0], first, now))
    out.update(hero="Go" if leave == 0 else str(leave), hero_unit="" if leave == 0 else "min", lead=lead,
               title=first["headsign"], subtitle=", ".join(bits),
               tone="warn" if first["catch"].get("delayed") else "good")
    m = route_map(pattern, first["stop_id"], bus if away is not None else None, others, lead["color"], first["name"])
    if m:
        out["map"] = m
    return out


def pair_chip(rows, now, ts, colors):
    """``pair`` (wide): the next bus you can make each way, side by side."""
    if ts is None:
        return {"key": "PRT", "value": "--", "tone": "default"}
    halves = []
    for d in ("INBOUND", "OUTBOUND"):
        mine = [r for r in rows if r["dir"].upper() == d and r["catch"] is not None]
        if not mine:
            halves.append({"key": d, "value": "No buses soon"})
            continue
        r = mine[0]
        later = _catchable(r, now)[1:2]
        leave = max(0, r["leave"])
        half = {"key": "TO " + r["headsign"].upper(), "lead": _lead(r, colors),
                "value": "Go now" if leave == 0 else "%d min" % leave}
        if later:
            half["sub"] = "then %d" % _leave_min(later[0], r, now)
        halves.append(half)
    return {"key": "PRT", "halves": halves, "value": " / ".join(h["value"] for h in halves),
            "tone": "good" if _fresh(now, ts) else "default", "rows": peek_rows(rows, now, colors)}
