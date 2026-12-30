"""PRT leave-by board logic, Kivy-free (tested in tests/test_prtboard.py).

Works on PRT's BusTime v3 responses:
  * getpredictions -> ``prd``: one entry per bus per stop, realtime only
    (``prdtm`` "YYYYMMDD HH:MM" local, ``dly`` delayed flag, ``psgld`` load).
  * getpatterns    -> ``ptr``: a route's shape per direction with its stops.
  * getservicebulletins -> ``sb``: notices and detours, per route.

Walking time is estimated from the straight-line distance from home to the stop,
padded for streets. Rows are sorted by when you'd need to leave to make the bus.
"""

import math
import re
import time

WALK_DETOUR = 1.25          # streets are longer than a straight line
WALK_M_PER_MIN = 80.0       # about 4.8 km/h
STATUS_LIVE, STATUS_LATE = "live", "late"

LOADS = {"EMPTY": "Empty", "HALF_EMPTY": "Half full", "FULL": "Full"}


# ── Text ───────────────────────────────────────────────────────────────────────

def ascii_text(text):
    import unicodedata
    s = unicodedata.normalize("NFKD", str(text or ""))
    s = s.replace("’", "'").replace("–", "-").replace("—", "-")
    return "".join(c for c in s if ord(c) < 128 and not unicodedata.combining(c)).strip()


_SMALL = {"of", "and", "at", "to", "the", "in", "on"}
# Abbreviations PRT writes in capitals that should stay that way.
_KEEP_UPPER = {"VA", "UPMC", "CCAC", "PNC", "CMU", "PPG", "PRT", "US", "PA", "NE", "NW", "SE", "SW",
               "II", "III", "IV", "YMCA", "AHN", "CVS", "HS", "MS"}


def nice_name(text):
    """PRT writes names in capitals: 'JANCEY ST + WELLESLEY' -> 'Jancey St / Wellesley'."""
    s = ascii_text(text).replace(" + ", " / ")
    words = []
    for i, w in enumerate(s.split()):
        low = w.lower()
        if w.upper().strip("().,") in _KEEP_UPPER:
            words.append(w.upper())
        elif i and low in _SMALL:
            words.append(low)
        elif re.match(r"^\d+[a-z]*$", low):            # 71A, 2nd
            words.append(w.upper() if re.match(r"^\d+[A-Z]$", w) else low)
        else:
            words.append("-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")))
    out = " ".join(words)
    return re.sub(r"\((\w)", lambda m: "(" + m.group(1).upper(), out)


def strip_html(text):
    return re.sub(r"<[^>]+>", "", str(text or ""))


# ── Time and distance ─────────────────────────────────────────────────────────

def parse_prdtm(text):
    """'20261213 16:03' (local time) -> epoch seconds, or None."""
    try:
        return time.mktime(time.strptime(str(text).strip(), "%Y%m%d %H:%M"))
    except (ValueError, TypeError):
        return None


def stop_distance(lat, lon, home_lat, home_lon):
    """Metres from home to a point, or inf if either is unknown."""
    if lat is None or lon is None or not home_lat or not home_lon:
        return float("inf")
    mlat = math.radians((home_lat + lat) / 2.0)
    dx = math.radians(lon - home_lon) * math.cos(mlat) * 6371000.0
    dy = math.radians(lat - home_lat) * 6371000.0
    return math.hypot(dx, dy)


def walk_minutes(distance_m):
    if distance_m is None or distance_m == float("inf"):
        return None
    return max(1, int(math.ceil(distance_m * WALK_DETOUR / WALK_M_PER_MIN)))


def minutes_until(t, now):
    return int((t - now) // 60)


# ── Board rows ─────────────────────────────────────────────────────────────────

def leave_rows(prds, stops, home_lat, home_lon, now, alerts=None, directions=None,
               tagger=None, skip=None):
    """One row per (route, direction), at the configured stop you can catch a
    bus from soonest, sorted by when to leave.

    ``stops`` maps stop id -> (lat, lon) (from the route patterns); ``alerts``
    maps route -> list (see ``bulletins_by_route``). ``directions`` keeps only
    those directions (``directions_for()``; None = both); ``tagger(rt, dir,
    stop, vid)`` names a trip's branch, e.g. "87S" (``make_tagger()``); ``skip``
    is a set of (route, time) the user passed on, never caught.
    Each row: rt, dir, name, headsign, stop, stop_id, stop_lat, stop_lon, walk,
    deps, catch, leave, alerts. ``deps`` are ``{"t", "delayed", "load", "vid",
    "des", "tag"}`` sorted by time; ``name`` is the caught bus's tag or the route.
    """
    groups = {}
    for p in prds or []:
        t = parse_prdtm(p.get("prdtm"))
        if t is None or t < now - 60:
            continue
        rdir = str(p.get("rtdir", ""))
        if directions and rdir.upper() not in directions:
            continue
        key = (str(p.get("rt", "")), rdir, str(p.get("stpid", "")))
        g = groups.setdefault(key, {"stpnm": p.get("stpnm"), "deps": {}})
        vid = str(p.get("vid", ""))
        dep = {"t": t, "delayed": bool(p.get("dly")), "load": LOADS.get(p.get("psgld"), ""),
               "vid": vid, "des": p.get("des", ""), "trip": str(p.get("tatripid") or ""),
               "tag": (tagger(key[0], rdir, key[2], vid) if tagger else "") or ""}
        g["deps"].setdefault((t, dep["vid"]), dep)

    best = {}
    for (rt, rdir, stpid), g in groups.items():
        deps = sorted(g["deps"].values(), key=lambda d: d["t"])
        lat, lon = (stops or {}).get(stpid, (None, None))
        walk = walk_minutes(stop_distance(lat, lon, home_lat, home_lon))
        catch, leave = None, None
        for d in deps:
            mins = minutes_until(d["t"], now)
            if skip and (rt, int(d["t"])) in skip:
                continue
            if walk is None or mins >= walk:
                catch, leave = d, mins - (walk or 0)
                break
        lead = catch or deps[0]
        row = {"rt": rt, "dir": rdir.title(), "name": lead["tag"] or ascii_text(rt) or "?",
               "headsign": nice_name(lead["des"]) or rdir.title(),
               "stop": nice_name(g["stpnm"]), "stop_id": stpid,
               "stop_lat": lat, "stop_lon": lon, "walk": walk,
               "deps": deps, "catch": catch, "leave": leave,
               "alerts": list((alerts or {}).get(rt, []))}
        k = (rt, rdir)
        if k not in best or _rank(row) < _rank(best[k]):
            best[k] = row
    return sorted(best.values(), key=_rank)


def _rank(row):
    if row["catch"] is None:
        return (1, 0, row["deps"][0]["t"])
    return (0, row["leave"], row["catch"]["t"])


def departure_status(dep):
    """(kind, text): PRT only flags a bus as delayed, it doesn't say by how much."""
    if dep.get("delayed"):
        return STATUS_LATE, "Delayed"
    return STATUS_LIVE, "Live"


def later_text(row, now, count=2):
    lead = row["catch"] or row["deps"][0]
    after = [d for d in row["deps"] if d["t"] > lead["t"]]
    mins = [str(minutes_until(d["t"], now)) for d in after[:count]]
    return ", ".join(mins) + " min" if mins else ""


# ── Service bulletins ──────────────────────────────────────────────────────────

def _clean_lines(text, title):
    lines = []
    for raw in strip_html(text).splitlines():
        x = ascii_text(raw)
        if not x or x == title or re.search(r"https?:|\b[\w-]+\.(org|com|ly|net)\b", x.lower()):
            continue
        if lines and lines[-1].endswith(":"):       # "IB:" then the times -> one line
            lines[-1] += " " + x
        else:
            lines.append(x)
    return "\n".join(lines)


def bulletins_by_route(sb, routes):
    """Service bulletins grouped by route: {rt: [{tag, serious, title, text}]}.
    A bulletin that names no route applies to all of ``routes``."""
    out = {rt: [] for rt in routes}
    for b in sb or []:
        title = ascii_text(strip_html(b.get("sbj"))) or "Service notice"
        effect = ascii_text(b.get("efct")).upper()
        serious = bool(effect) or str(b.get("prty", "")).lower() == "high"
        item = {"tag": effect if effect else "NOTICE", "serious": serious, "title": title,
                "text": _clean_lines(b.get("brf") or b.get("dtl"), title)}
        named = {str(s.get("rt")) for s in b.get("srvc") or [] if s.get("rt")}
        for rt in routes:
            if not named or rt in named:
                if all(a["title"] != title for a in out[rt]):
                    out[rt].append(item)
    for rt in out:
        out[rt].sort(key=lambda a: not a["serious"])
    return out


def alerts_summary(row):
    alerts = row.get("alerts") or []
    if not alerts:
        return ""
    first = alerts[0]
    if first["serious"]:
        return "%s on the %s: %s" % (first["tag"].capitalize(), row["name"], first["title"])
    return "%d service notice%s on the %s" % (len(alerts), "" if len(alerts) == 1 else "s", row["name"])


# ── Route patterns, colours and the map ────────────────────────────────────────

def parse_patterns(ptr):
    """getpatterns ``ptr`` -> [{pid, dir, points[(lat, lon)], stops[(lat, lon, stpid, name)]}]."""
    out = []
    for p in ptr or []:
        pts = sorted(p.get("pt") or [], key=lambda x: x.get("seq", 0))
        points, stops = [], []
        for x in pts:
            try:
                lat, lon = float(x["lat"]), float(x["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            points.append((lat, lon))
            if x.get("typ") == "S":
                stops.append((lat, lon, str(x.get("stpid", "")), x.get("stpnm", "")))
        out.append({"pid": p.get("pid"), "dir": str(p.get("rtdir", "")), "points": points, "stops": stops})
    return out


def stop_locations(patterns):
    """stop id -> (lat, lon) across every pattern."""
    out = {}
    for p in patterns:
        for lat, lon, sid, _name in p["stops"]:
            out.setdefault(sid, (lat, lon))
    return out


def pick_pattern(patterns, direction, stop_id):
    """The pattern for this direction that serves the stop (longest if several)."""
    d = str(direction).upper()
    same = [p for p in patterns if p["dir"].upper() == d and p["points"]]
    serving = [p for p in same if any(s[2] == stop_id for s in p["stops"])]
    cands = serving or same or [p for p in patterns if p["points"]]
    return max(cands, key=lambda p: len(p["stops"])) if cands else None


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


def hex_rgba(value, fallback):
    s = str(value or "").lstrip("#")
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0, 1.0)
    except ValueError:
        return fallback


def text_on(rgba):
    """White or near-black text, whichever reads better on this colour."""
    r, g, b = rgba[:3]
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return (0.1, 0.1, 0.1, 1) if lum > 0.6 else (1, 1, 1, 1)


def badge_color(rgba):
    """PRT's route colours include near-white and pure yellow: keep the hue but
    darken anything too light to carry white text, so every badge reads."""
    r, g, b = rgba[:3]
    lum = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if lum <= 0.55:
        return tuple(rgba[:3]) + (1.0,)
    k = 0.55 / lum
    return (r * k, g * k, b * k, 1.0)


def _nearest_index(points, lat, lon):
    k = math.cos(math.radians(lat))
    return min(range(len(points)),
               key=lambda i: (points[i][0] - lat) ** 2 + ((points[i][1] - lon) * k) ** 2)


def stops_away(pattern, stop_id, lat, lon, passed=None):
    """How many stops a bus at (lat, lon) has yet to reach up to and including
    ``stop_id`` along ``pattern`` (0 = it is at your stop), None if the stop
    isn't on the pattern, or *passed* (None unless given) if the bus is already
    past it. Pure, unit-tested."""
    if not pattern or not pattern.get("points"):
        return None
    points = pattern["points"]
    stops = [(_nearest_index(points, s[0], s[1]), s[2]) for s in pattern["stops"]]
    mine = [i for i, sid in stops if sid == stop_id]
    if not mine:
        return None
    target = mine[0]
    bus = _nearest_index(points, lat, lon)
    if bus > target:
        return passed
    return sum(1 for i, _sid in stops if bus < i <= target)


def vehicle(vehicles, vid):
    """(lat, lon) of vehicle *vid* in a getvehicles list, or None."""
    for v in vehicles or []:
        if str(v.get("vid", "")) == str(vid):
            try:
                return float(v["lat"]), float(v["lon"])
            except (KeyError, TypeError, ValueError):
                return None
    return None


def vehicles_for(vehicles, direction):
    """Live buses for one direction as [(lat, lon, heading, vehicle id)]."""
    d = str(direction).upper()
    out = []
    for v in vehicles or []:
        if str(v.get("rtdir", "")).upper() != d:
            continue
        try:
            out.append((float(v["lat"]), float(v["lon"]), float(v.get("hdg") or 0), str(v.get("vid", ""))))
        except (KeyError, TypeError, ValueError):
            continue
    return out


# ── Preferred direction ─────────────────────────────────────────────────────────

DIRECTION_CHOICES = ("Both", "Inbound", "Outbound", "By time of day")
SWITCH_HOUR = 12             # "By time of day": inbound before noon, outbound after


def directions_for(setting, hour):
    """The directions Home shows for the ``[prt] direction`` setting, as a set of
    PRT's ``rtdir`` values, or None for both. Pure, unit-tested."""
    s = str(setting or "").strip().lower()
    if s.startswith("in"):
        return {"INBOUND"}
    if s.startswith("out"):
        return {"OUTBOUND"}
    if s.startswith("by") or "time" in s:
        return {"INBOUND"} if hour < SWITCH_HOUR else {"OUTBOUND"}
    return None


# ── Branches of one route (87S / 87M) ───────────────────────────────────────────
# PRT sends "87" for both branches of the 87. Each branch is its own shape
# (pattern), and every live bus reports the shape it is driving, so a branch is
# named by a street only it uses ("87S=Stanton, 87M=Jancey").

def parse_variants(text, routes):
    """``[prt] variants`` -> [{"tag", "rt", "street"}]. The route is the longest
    configured route the tag starts with ("87S" -> "87"). Pure, unit-tested."""
    out = []
    for part in re.split(r"[,;]", str(text or "")):
        if "=" not in part:
            continue
        tag, street = (ascii_text(x).strip() for x in part.split("=", 1))
        tag = tag.upper().replace(" ", "")[:5]
        if not tag or not street:
            continue
        rts = [r for r in routes if tag.startswith(str(r).upper()) and tag != str(r).upper()]
        if rts:
            out.append({"tag": tag, "rt": max(rts, key=len), "street": street.upper()})
    return out


def variant_pids(variants, patterns_by_rt):
    """{pattern id: tag}. In each direction, a branch is the shape with the most
    stops on its street (at least 3, and 3 more than any other shape there)."""
    out = {}
    for v in variants:
        pats = patterns_by_rt.get(v["rt"]) or []
        for d in {p["dir"] for p in pats}:
            counts = sorted(((sum(1 for s in p["stops"] if v["street"] in str(s[3] if len(s) > 3 else "").upper()),
                              p["pid"]) for p in pats if p["dir"] == d), key=lambda c: -c[0])
            if counts and counts[0][0] >= 3 and (len(counts) == 1 or counts[0][0] - counts[1][0] >= 3):
                out[counts[0][1]] = v["tag"]
    return out


def make_tagger(variants, patterns_by_rt, vehicles):
    """A ``tagger(rt, dir, stop_id, vid)`` for ``leave_rows``, or None when no
    branches are named. A trip's branch comes from its bus's live shape; failing
    that, from the stop when only one branch stops there; else "" (just the route)."""
    pid_tags = variant_pids(variants, patterns_by_rt)
    if not pid_tags:
        return None
    tagged_rts = {v["rt"] for v in variants}
    vid_pid = {}
    for v in vehicles or []:
        try:
            vid_pid[str(v.get("vid", ""))] = int(v.get("pid"))
        except (TypeError, ValueError):
            pass
    by_stop = {}
    for rt in tagged_rts:
        for p in patterns_by_rt.get(rt) or []:
            for s in p["stops"]:
                by_stop.setdefault((rt, p["dir"].upper(), s[2]), set()).add(pid_tags.get(p["pid"], ""))

    def tagger(rt, rdir, stop_id, vid):
        if rt not in tagged_rts:
            return ""
        pid = vid_pid.get(str(vid))
        if pid is not None:
            return pid_tags.get(pid, "")
        tags = by_stop.get((rt, str(rdir).upper(), str(stop_id)), set())
        return next(iter(tags)) if len(tags) == 1 else ""
    return tagger
