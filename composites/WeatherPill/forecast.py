"""Pure weather summarising for the Home weather pill and panel (no Kivy).

``snapshot(WEATHER)`` copies what the pill needs out of the weather service
into plain data; ``pill(snap, now)`` and ``panel(snap, now)`` turn that into
display strings. Keeping this Kivy-free means the state rules (what the pill's
second half says) are unit-tested headlessly: test_forecast.py.

Times from tomorrow.io are ISO-8601 UTC ("2026-12-11T21:00:00Z"); everything
shown is local time.
"""

from datetime import datetime, timedelta, timezone

STALE_SECONDS = 3600          # older data shows "Updated N h ago"
CHANGE_HOURS = 6              # look this far ahead for "Snow at 4 PM"
WET_POP = 30                  # precip probability (%) that counts as "coming"
ALERT_SEVERITIES = ("extreme", "severe", "moderate")
_HOUR = timedelta(hours=1)

# tomorrow.io weather codes
_CONDITION = {
    1000: "Clear", 1100: "Mostly clear", 1101: "Partly cloudy",
    1102: "Mostly cloudy", 1001: "Cloudy", 2000: "Fog", 2100: "Light fog",
    4000: "Drizzle", 4001: "Rain", 4200: "Light rain", 4201: "Heavy rain",
    5000: "Snow", 5001: "Flurries", 5100: "Light snow", 5101: "Heavy snow",
    6000: "Freezing drizzle", 6001: "Freezing rain",
    6200: "Light freezing rain", 6201: "Heavy freezing rain",
    7000: "Ice pellets", 7101: "Heavy ice pellets", 7102: "Light ice pellets",
    8000: "Thunderstorms",
}

# Precipitation families: (noun for "X at 4 PM", verb for "X-ing now")
_FAMILY = {
    "rain": ("Rain", "Raining"),
    "snow": ("Snow", "Snowing"),
    "ice": ("Freezing rain", "Icy"),
    "storm": ("Storms", "Storming"),
}

# MaterialIcons codepoints (all verified present in the bundled font)
GLYPH_SUN = "\ue430"        # wb_sunny
GLYPH_MOON = "\uef44"       # bedtime
GLYPH_PARTLY = "\ue42d"     # wb_cloudy
GLYPH_CLOUD = "\ue2bd"      # cloud
GLYPH_FOG = "\ue818"        # foggy
GLYPH_RAIN = "\ue798"       # water_drop
GLYPH_SNOW = "\ueb3b"       # ac_unit
GLYPH_STORM = "\uebdb"      # thunderstorm
GLYPH_ALERT = "\ue002"      # warning

TONE_DEFAULT = "default"
TONE_CHANGE = "change"      # something is coming: accent note
TONE_NOW = "now"            # precipitating now: tinted icon
TONE_ALERT = "alert"        # amber pill
TONE_STALE = "stale"        # dimmed, dashed border
TONE_SETUP = "setup"        # accent note, "--" temperature


def normalize(code):
    """(4-digit code, is_night) for any tomorrow.io weather code, else (None, False).

    ``weatherCode`` is the basic 4-digit set (1000 clear, 4001 rain...).
    ``weatherCodeDay``/``Night`` use 5-digit codes: an extended 4-digit code
    (which adds mixes such as 4204 "partly cloudy and drizzle") followed by a
    day (0) or night (1) digit, e.g. 42040 or 10001.
    """
    try:
        code = int(code)
    except (TypeError, ValueError):
        return None, False
    if code >= 10000:
        return code // 10, code % 10 == 1
    return code, False


def family(code):
    """Precipitation family of a weather code, or None for dry weather."""
    code, _ = normalize(code)
    if code is None:
        return None
    if 8000 <= code < 9000:
        return "storm"
    if 6000 <= code < 8000:
        return "ice"
    if 5000 <= code < 6000:
        return "snow"
    if 4000 <= code < 5000:
        return "rain"
    return None


# Fallback wording by category, for extended codes without their own name.
_FAMILY_CONDITION = {"storm": "Thunderstorms", "snow": "Snow", "rain": "Rain"}


def condition(code):
    code, _ = normalize(code)
    if code is None:
        return ""
    if code in _CONDITION:
        return _CONDITION[code]
    fam = family(code)
    if fam == "ice":
        return "Ice pellets" if code >= 7000 else "Freezing rain"
    if fam:
        return _FAMILY_CONDITION[fam]
    if 2000 <= code < 3000:
        return "Fog"
    if code == 1103:
        return "Partly cloudy"
    return ""


def glyph(code, is_day=True):
    code, night = normalize(code)
    if night:
        is_day = False
    fam = family(code)
    if fam == "storm":
        return GLYPH_STORM
    if fam in ("snow", "ice"):
        return GLYPH_SNOW
    if fam == "rain":
        return GLYPH_RAIN
    if code is None:
        return GLYPH_CLOUD
    if 2000 <= code < 3000:
        return GLYPH_FOG
    if code in (1000, 1100):
        return GLYPH_SUN if is_day else GLYPH_MOON
    if code in (1101, 1103):
        return GLYPH_PARTLY if is_day else GLYPH_MOON
    return GLYPH_CLOUD          # 1001 cloudy, 1102 mostly cloudy, 0 unknown


def parse_time(value):
    """ISO-8601 UTC string (or datetime) -> aware UTC datetime, else None."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def deg(value):
    try:
        return "%d°" % round(float(value))
    except (TypeError, ValueError):
        return "--°"


def hour_label(dt, short=False):
    """Local '4 PM' (or '4p' when short)."""
    local = dt.astimezone()
    h = local.hour % 12 or 12
    if short:
        return "%d%s" % (h, "a" if local.hour < 12 else "p")
    return "%d %s" % (h, "AM" if local.hour < 12 else "PM")


def clock_label(dt):
    local = dt.astimezone()
    return "%d:%02d" % (local.hour % 12 or 12, local.minute)


def compass(degrees):
    try:
        i = int((float(degrees) % 360) / 45.0 + 0.5) % 8
    except (TypeError, ValueError):
        return ""
    return ("N", "NE", "E", "SE", "S", "SW", "W", "NW")[i]


def uv_word(uv):
    try:
        uv = float(uv)
    except (TypeError, ValueError):
        return ""
    if uv < 3:
        return "Low"
    if uv < 6:
        return "Mod"
    if uv < 8:
        return "High"
    return "V.High"


# ── Snapshot ──────────────────────────────────────────────────────────────


def snapshot(service, configured=None):
    """Copy the weather service's state into plain data (cheap, main thread)."""
    hours = []
    for item in getattr(service, "future", None) or []:
        try:
            v = item.get("values", {})
            hours.append({
                "time": parse_time(item.get("startTime")),
                "code": v.get("weatherCode"),
                "temp": v.get("temperature"),
                "pop": v.get("precipitationProbability") or 0,
            })
        except AttributeError:
            continue
    days = []
    for item in getattr(service, "future_daily", None) or []:
        try:
            v = item.get("values", {})
            days.append({
                "time": parse_time(item.get("startTime")),
                "code": v.get("weatherCodeDay", v.get("weatherCode")),
            })
        except AttributeError:
            continue
    alerts = []
    for ins in getattr(service, "insights", None) or []:
        try:
            alerts.append({
                "title": ins.title or ins.insight.title(),
                "severity": getattr(ins, "severity", "unknown"),
                "start": parse_time(getattr(ins, "start_time", None)),
                "end": parse_time(getattr(ins, "end_time", None)),
                "description": getattr(ins, "description", None) or "",
            })
        except AttributeError:
            continue
    if configured is None:
        configured = bool(getattr(service, "enabled", 0)) and bool(getattr(service, "api_key", ""))
    return {
        "configured": configured,
        "available": bool(getattr(service, "data_avail", False)),
        "updated_at": getattr(service, "updated_at", None),
        "temp": getattr(service, "temperature", None),
        "feels": getattr(service, "feels_like", None),
        "code": getattr(service, "weather_code", None),
        "is_day": _is_day(service),
        "humidity": getattr(service, "humidity", None),
        "wind": getattr(service, "wind_speed", None),
        "wind_dir": getattr(service, "wind_direction", None),
        "uv": getattr(service, "uv_index", None),
        "pop": getattr(service, "precip_propability", None),
        "sunset": parse_time(getattr(service, "sunset_time", None)),
        "hours": [h for h in hours if h["time"] is not None],
        "days": [d for d in days if d["time"] is not None],
        "alerts": alerts,
    }


def _is_day(service):
    try:
        return bool(service.is_currently_day())
    except Exception:
        return True


# ── Pill ──────────────────────────────────────────────────────────────────


def active_alerts(snap, now):
    """Alerts in force now (or starting within the hour), most severe first."""
    rank = {"extreme": 3, "severe": 2, "moderate": 1}
    out = []
    for a in snap.get("alerts", []):
        if a.get("severity") not in ALERT_SEVERITIES:
            continue
        if a.get("end") and a["end"] <= now:
            continue
        if a.get("start") and (a["start"] - now).total_seconds() > 3600:
            continue
        out.append(a)
    out.sort(key=lambda a: -rank.get(a["severity"], 0))
    return out


def _upcoming(snap, now, hours):
    return [h for h in snap.get("hours", [])
            if now <= h["time"] + _HOUR and (h["time"] - now).total_seconds() <= hours * 3600]


def high_low(snap, now, hours=24):
    temps = [h["temp"] for h in _upcoming(snap, now, hours) if h["temp"] is not None]
    if snap.get("temp") is not None:
        temps.append(snap["temp"])
    if not temps:
        return None, None
    return max(temps), min(temps)


def pill(snap, now=None):
    """What the pill shows: {"temp", "note", "tone", "glyph"}."""
    now = now or datetime.now(timezone.utc)
    code = snap.get("code")
    g = glyph(code, snap.get("is_day", True))
    if not snap.get("configured"):
        return {"temp": "--°", "note": "Add API key in Settings", "tone": TONE_SETUP, "glyph": GLYPH_CLOUD}
    updated = snap.get("updated_at")
    if not snap.get("available") or updated is None:
        return {"temp": "--°", "note": "Updating...", "tone": TONE_STALE, "glyph": GLYPH_CLOUD}
    temp = deg(snap.get("temp"))
    age = now.timestamp() - updated
    if age > STALE_SECONDS:
        return {"temp": temp, "note": "Updated %d h ago" % int(age // 3600), "tone": TONE_STALE, "glyph": g}
    alerts = active_alerts(snap, now)
    if alerts:
        return {"temp": temp, "note": alerts[0]["title"], "tone": TONE_ALERT, "glyph": GLYPH_ALERT}
    fam = family(code)
    ahead = _upcoming(snap, now, 12)
    if fam:
        verb = _FAMILY[fam][1]
        for h in ahead:
            if h["time"] > now and family(h["code"]) != fam:
                return {"temp": temp, "note": "%s · ends %s" % (verb, hour_label(h["time"])), "tone": TONE_NOW, "glyph": g}
        return {"temp": temp, "note": verb, "tone": TONE_NOW, "glyph": g}
    for h in _upcoming(snap, now, CHANGE_HOURS):
        hf = family(h["code"])
        if h["time"] > now and hf and (h["pop"] or 0) >= WET_POP:
            return {"temp": temp, "note": "%s at %s" % (_FAMILY[hf][0], hour_label(h["time"])), "tone": TONE_CHANGE, "glyph": g}
    hi, lo = high_low(snap, now)
    if hi is None:
        return {"temp": temp, "note": condition(code), "tone": TONE_DEFAULT, "glyph": g}
    return {"temp": temp, "note": "H %s  L %s" % (deg(hi), deg(lo)), "tone": TONE_DEFAULT, "glyph": g}


# ── Panel ─────────────────────────────────────────────────────────────────


def summary_line(snap, now):
    """One plain sentence about what's next, for the panel."""
    p = pill(snap, now)
    if p["tone"] in (TONE_CHANGE, TONE_NOW):
        return p["note"] + "."
    hi, lo = high_low(snap, now)
    cond = condition(snap.get("code")) or "Dry"
    if hi is None:
        return cond + "."
    return "%s. High %s, low %s over the next 24 hours." % (cond, deg(hi), deg(lo))


def hourly(snap, now, count=8, step=2):
    """Every ``step`` hours from now: [{"label", "temp", "pop", "glyph"}]."""
    out = []
    for h in _upcoming(snap, now, count * step + 1)[::step]:
        out.append({
            "label": hour_label(h["time"], short=True),
            "temp": deg(h["temp"]),
            "pop": max(0, min(100, int(h["pop"] or 0))),
            "glyph": glyph(h["code"], 6 <= h["time"].astimezone().hour < 18),
        })
        if len(out) >= count:
            break
    return out


def daily(snap, now, count=4):
    """Next ``count`` days after today: [{"name", "cond", "lo", "hi", "glyph"}],
    plus the overall range for drawing the bars (lo/hi as numbers)."""
    by_day = {}
    for h in snap.get("hours", []):
        if h["temp"] is None:
            continue
        d = h["time"].astimezone().date()
        by_day.setdefault(d, []).append(h["temp"])
    codes = {d["time"].astimezone().date(): d["code"] for d in snap.get("days", [])}
    today = now.astimezone().date()
    rows = []
    for d in sorted(by_day):
        if d <= today or len(by_day[d]) < 12:      # skip today and partial days
            continue
        temps = by_day[d]
        code = codes.get(d)
        rows.append({"name": d.strftime("%a"), "cond": condition(code) or "",
                     "lo": min(temps), "hi": max(temps), "glyph": glyph(code)})
        if len(rows) >= count:
            break
    return rows


def stats(snap):
    """The small stat tiles: [(KEY, value)]."""
    wind = snap.get("wind")
    out = []
    if wind is not None:
        out.append(("WIND", ("%d %s" % (round(float(wind)), compass(snap.get("wind_dir")))).strip()))
    if snap.get("humidity") is not None:
        out.append(("HUMID", "%d%%" % round(float(snap["humidity"]))))
    if snap.get("uv") is not None:
        out.append(("UV", ("%d %s" % (round(float(snap["uv"])), uv_word(snap["uv"]))).strip()))
    if snap.get("pop") is not None:
        out.append(("PRECIP", "%d%%" % round(float(snap["pop"]))))
    if snap.get("sunset"):
        out.append(("SUNSET", clock_label(snap["sunset"])))
    return out
