"""What the Dev Tools screen says about the Pi, from raw readings.

Kivy-free, tested headlessly (tests/test_view.py): temperature against its
limit, the firmware's throttle flags, the vitals, and the PiHome log folded
into one row per problem.
"""

import re

TEMP_LIMIT = 85.0      # the Pi's firmware starts slowing down at 80-85 C
WARM_AT = 60.0
HOT_AT = 75.0

PAGES = ["Status", "Log", "Tools"]
LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR"]
LOG_LABELS = ["Debug", "Info", "Warning", "Error"]

# vcgencmd get_throttled bits.
UNDERVOLT_NOW, CAPPED_NOW, THROTTLED_NOW, SOFTTEMP_NOW = 0x1, 0x2, 0x4, 0x8
UNDERVOLT_SINCE, CAPPED_SINCE, THROTTLED_SINCE, SOFTTEMP_SINCE = 0x10000, 0x20000, 0x40000, 0x80000


def parse_temp(text):
    """'64.5' or "temp=64.5'C" -> 64.5; anything else -> None."""
    m = re.search(r"-?\d+(\.\d+)?", str(text or ""))
    return float(m.group(0)) if m else None


def parse_throttled(text):
    """'throttled=0x20000' or '0x20000' -> 131072; None when unknown."""
    m = re.search(r"0x[0-9a-fA-F]+", str(text or ""))
    return int(m.group(0), 16) if m else None


def throttle_note(bits):
    """One sentence on what the firmware flags say, or ''."""
    if not bits:
        return ""
    if bits & UNDERVOLT_NOW:
        return "The power supply is too weak right now."
    if bits & (CAPPED_NOW | THROTTLED_NOW | SOFTTEMP_NOW):
        return "It is slowing itself down right now to cool off."
    if bits & UNDERVOLT_SINCE:
        return "The power supply dipped since boot. A 2.5 A supply helps."
    if bits & (CAPPED_SINCE | THROTTLED_SINCE | SOFTTEMP_SINCE):
        return "It has slowed itself down since boot to cool off."
    return ""


def health(temp, bits):
    """(header text, tone, card title, card note) from temperature and flags."""
    now = bool(bits) and bool(bits & (UNDERVOLT_NOW | CAPPED_NOW | THROTTLED_NOW | SOFTTEMP_NOW))
    note = throttle_note(bits)
    if bits and bits & UNDERVOLT_NOW:
        return "Low power", "danger", "Not enough power", note
    if temp is None:
        return "Running", "good", "No temperature here", note or "Only a Raspberry Pi reports it."
    if temp >= HOT_AT or now:
        return "Running hot", "danger", "Too hot", note or "Give it some air: a fan or heatsink helps."
    if temp >= WARM_AT:
        extra = " A fan or heatsink helps if this happens often." if note else ""
        return "Running warm", "warn", "Warm, but fine", (note + extra).strip() or "Well under its limit."
    return "Running well", "good", "Cool", note or "Well under its limit."


def temp_frac(temp):
    if temp is None:
        return 0.0
    return max(0.0, min(1.0, temp / TEMP_LIMIT))


def duration(seconds):
    """Seconds as '1d 21h', '3h 5m' or '4 min'."""
    try:
        s = max(0, int(seconds))
    except (TypeError, ValueError):
        return "--"
    d, rest = divmod(s, 86400)
    h, rest = divmod(rest, 3600)
    m = rest // 60
    if d:
        return "%dd %dh" % (d, h)
    if h:
        return "%dh %dm" % (h, m)
    return "%d min" % m


def vitals(mem, disk, load, cores, up_s, app_s):
    """[(icon, label, value, sub, frac or None, tone)] for the four readings."""
    rows = []
    total = mem.get("total_mb") or 0
    used = mem.get("used_mb") or 0
    frac = used / float(total) if total else 0.0
    rows.append(("memory", "MEMORY", "%d MB" % used if total else "--",
                 "of %d MB" % total if total else "", frac,
                 "warn" if frac > 0.85 else "accent"))
    dt, du = disk.get("total_gb") or 0, disk.get("used_gb") or 0
    frac = du / float(dt) if dt else 0.0
    rows.append(("sd_storage", "SD CARD", "%s GB" % _num(du) if dt else "--",
                 "of %s GB" % _num(dt) if dt else "", frac,
                 "warn" if frac > 0.85 else "good"))
    if load is None or not cores:
        rows.append(("show_chart", "CPU", "--", "", None, "good"))
    else:
        pct = max(0.0, min(1.0, load / float(cores)))
        word = "quiet" if pct < 0.25 else ("busy" if pct < 0.75 else "working hard")
        rows.append(("show_chart", "CPU", "%d%%" % round(pct * 100), "%d cores, %s" % (cores, word),
                     pct, "warn" if pct >= 0.75 else "good"))
    rows.append(("schedule", "UP FOR", duration(up_s) if up_s is not None else "--",
                 "PiHome: %s" % duration(app_s), None, "accent"))
    return rows


def _num(x):
    return ("%.1f" % x).rstrip("0").rstrip(".")


# ── The log ──

LINE = re.compile(r"^(\d{4}-\d\d-\d\d) (\d\d:\d\d):\d\d,\d+ : \[ (\w+) \] : (.*)$")
_NOISE = re.compile(r"\d+")


def parse_log(text):
    """[{level, time, source, message}], oldest first. A line that doesn't
    start an entry (a traceback) is folded into the entry before it."""
    out = []
    for raw in (text or "").splitlines():
        m = LINE.match(raw)
        if not m:
            if out and raw.strip():
                out[-1]["detail"] = (out[-1].get("detail", "") + "\n" + raw).strip()
            continue
        level = m.group(3).upper()
        level = "WARNING" if level == "WARN" else level
        src, msg = split_source(m.group(4).strip())
        out.append({"level": level, "time": m.group(2), "source": src, "message": msg})
    return out


def split_source(message):
    """'BambuLab service: MQTT error: x' -> ('BambuLab', 'MQTT error: x')."""
    head, sep, rest = message.partition(":")
    if sep and 0 < len(head) <= 32 and rest.strip() and " " not in head.strip().replace(" service", ""):
        name = head.strip()
        if name.endswith(" service"):
            name = name[: -len(" service")]
        return name, rest.strip()
    return "PiHome", message


def problems(entries, show_all=False, limit=40):
    """One row per distinct problem, newest first: {level, source, message,
    time (the last one), count}. Numbers are ignored when matching, so
    'timeout after 3 s' and 'timeout after 4 s' fold together."""
    keep = ("WARNING", "ERROR", "CRITICAL") if not show_all else None
    groups = {}
    order = []
    for e in entries:
        if keep and e["level"] not in keep:
            continue
        key = (e["level"], e["source"], _NOISE.sub("#", e["message"]))
        g = groups.get(key)
        if g is None:
            g = dict(e, count=0)
            groups[key] = g
        g.update(time=e["time"], message=e["message"])
        g["count"] += 1
        if key in order:
            order.remove(key)
        order.append(key)
    rows = [groups[k] for k in reversed(order)]
    return rows[:limit]


def log_summary(entries):
    errors = sum(1 for e in entries if e["level"] in ("ERROR", "CRITICAL"))
    warns = sum(1 for e in entries if e["level"] == "WARNING")
    kinds = len(problems(entries, limit=10 ** 6))
    if not errors and not warns:
        return "Nothing went wrong since PiHome started"
    return "%s, %s; %s" % (_plural(errors, "error"), _plural(warns, "warning"),
                           "repeats folded into %s" % _plural(kinds, "row"))


def _plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def short_message(message, n=90):
    m = message.replace("\n", " ")
    return m if len(m) <= n else m[: n - 3].rstrip() + "..."


def version_text(info):
    """{'hash','ago','subject'} -> (line, quote)."""
    if not info or not info.get("hash"):
        return "Version unknown", ""
    ago = (info.get("ago") or "a while ago")
    for long_, short in ((" minutes", " min"), (" minute", " min"), (" hours", " hr"), (" hour", " hr"),
                         (" seconds", " s")):
        ago = ago.replace(long_, short)
    return "%s, updated %s" % (info["hash"], ago), info.get("subject", "")


def level_index(level):
    level = (level or "INFO").strip().upper()
    return LOG_LEVELS.index(level) if level in LOG_LEVELS else 1
