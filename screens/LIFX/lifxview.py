"""What the LIFX screen shows, from a service snapshot. No Kivy.

The screen draws these dicts and sends intent back to ``LIFX_SERVICE``; keeping
the rules here means they can be tested under a bare ``python3``::

    python3 screens/LIFX/tests/test_view.py

A snapshot is ``LIFX_SERVICE.get_snapshot()``: ``bulbs`` (serial -> entry with
raw u16 hue/saturation/brightness, kelvin, power, online, color, label, group),
``rooms`` (``targeting.group_index``), ``scenes``, ``enabled``, ``scanning``,
``error``.
"""

from screens.LIFX.protocol import U16, KELVIN_MAX, KELVIN_MIN, hsbk_from_pct, hsbk_to_rgb
from screens.LIFX.scenes import SOURCE_CLOUD, resolve_scene_states
from screens.LIFX.targeting import merge_kelvin_ranges

ALL = None                 # the "All lights" key in the rail

# Quick colours in the sheet: (hue 0-360, saturation 0-100), two rows of six.
SWATCHES = [(0, 100), (30, 100), (45, 85), (120, 80), (180, 90), (220, 90),
            (280, 70), (320, 70), (20, 90), (330, 80), (160, 60), (260, 40)]

KELVIN_PRESETS = [("Candle", 1500), ("Warm", 2700), ("Soft", 3000),
                  ("Neutral", 4000), ("Cool", 5000), ("Daylight", 6500)]

WHITE_SATURATION = 5.0     # below this a light reads as white, not a colour


# ── Small helpers ───────────────────────────────────────────────────────────

def plural(n, word):
    return "%d %s%s" % (n, word, "" if n == 1 else "s")


def online(entry):
    return bool(entry.get("online", True))


def pct(raw):
    """Raw u16 -> 0-100."""
    try:
        return max(0.0, min(100.0, float(raw or 0) / U16 * 100.0))
    except (TypeError, ValueError):
        return 0.0


def light_rgb(entry):
    """The colour a light glows, at full brightness (0-1 floats).

    Brightness is left out on purpose: a light at 5% is still that colour, and
    drawing it dim makes it look off (the old scene dots went black)."""
    r, g, b = hsbk_to_rgb(entry.get("hue", 0) or 0, entry.get("saturation", 0) or 0,
                          U16, entry.get("kelvin", 3500) or 3500)
    return [r / 255.0, g / 255.0, b / 255.0, 1.0]


def state_rgb(state):
    """A scene state's colour at full brightness (user units in, 0-1 out)."""
    hsbk = hsbk_from_pct(state.get("hue", 0) or 0, state.get("saturation", 0) or 0, 100,
                         state.get("kelvin", 3500) or 3500)
    r, g, b = hsbk_to_rgb(*hsbk)
    return [r / 255.0, g / 255.0, b / 255.0, 1.0]


def kelvin_name(kelvin):
    """The nearest preset's name: 2700 -> 'Warm'."""
    best = min(KELVIN_PRESETS, key=lambda p: abs(p[1] - (kelvin or 3500)))
    return best[0]


def on_text(on_count, count, offline=0):
    """'Off', 'On', '2 of 3 on', with ', 1 offline' when some don't answer."""
    if count <= 0:
        text = "No lights"
    elif on_count == 0:
        text = "Off"
    elif on_count == count and count == 1:
        text = "On"
    elif on_count == count:
        text = "All on"
    else:
        text = "%d of %d on" % (on_count, count)
    if offline:
        text += ", %d offline" % offline
    return text


def _stats(bulbs, serials):
    entries = [bulbs[s] for s in serials if s in bulbs]
    lit = [e for e in entries if e.get("power") and online(e)]
    offline = sum(1 for e in entries if not online(e))
    measured = lit or entries
    bri = (sum(pct(e.get("brightness")) for e in measured) / len(measured)) if measured else 0.0
    return entries, lit, offline, bri


# ── The rail ────────────────────────────────────────────────────────────────

def rail(snapshot):
    """[{"key", "name", "sub", "on"}]: All lights first, then each room."""
    bulbs = snapshot.get("bulbs") or {}
    serials = sorted(bulbs)
    _, lit, offline, _ = _stats(bulbs, serials)
    items = [{"key": ALL, "name": "All lights", "sub": on_text(len(lit), len(serials), offline),
              "on": bool(lit)}]
    for room in snapshot.get("rooms") or []:
        _, lit, offline, _ = _stats(bulbs, room["serials"])
        items.append({"key": room["name"], "name": room["name"],
                      "sub": on_text(len(lit), len(room["serials"]), offline),
                      "on": bool(lit)})
    return items


def selection_serials(snapshot, key):
    """The serials for a rail key, or None when that room is gone."""
    bulbs = snapshot.get("bulbs") or {}
    if key is ALL:
        return sorted(bulbs)
    for room in snapshot.get("rooms") or []:
        if room["name"] == key:
            return list(room["serials"])
    return None


# ── A room (the main page) ──────────────────────────────────────────────────

def tile(serial, entry):
    on = bool(entry.get("power"))
    up = online(entry)
    level = int(round(pct(entry.get("brightness"))))
    if not up:
        sub = "Not responding"
    elif on:
        sub = "%d%%" % level
    else:
        sub = "Off"
    return {
        "serial": serial,
        "name": entry.get("label") or serial,
        "on": on and up,
        "online": up,
        "sub": sub,
        "warn": not up,
        "white_only": not entry.get("color", True),
        "rgb": light_rgb(entry),
    }


def room_view(snapshot, key):
    """The page for a rail key. Falls back to All lights if the room is gone."""
    serials = selection_serials(snapshot, key)
    if serials is None:
        key, serials = ALL, selection_serials(snapshot, ALL)
    bulbs = snapshot.get("bulbs") or {}
    entries, lit, offline, bri = _stats(bulbs, serials)
    return {
        "key": key,
        "title": "All lights" if key is ALL else key,
        "sub": on_text(len(lit), len(entries), offline),
        "serials": serials,
        "any_on": bool(lit),
        "brightness": bri,
        "tiles": [tile(s, bulbs[s]) for s in serials if s in bulbs],
    }


def structure(snapshot):
    """What the widgets are built from; state changes don't change it."""
    rooms = tuple((r["name"], tuple(r["serials"])) for r in snapshot.get("rooms") or [])
    return rooms


# ── The sheet (one light, or a room) ────────────────────────────────────────

def sheet_target(snapshot, serials, title, sub=None):
    """Values for the colour / white sheet over ``serials``."""
    bulbs = snapshot.get("bulbs") or {}
    entries, lit, offline, bri = _stats(bulbs, serials)
    source = None
    for e in lit:
        if e.get("color", True):
            source = e
            break
    source = source or (lit[0] if lit else (entries[0] if entries else {}))
    hue = float(source.get("hue", 0) or 0) / U16 * 360.0
    sat = pct(source.get("saturation"))
    kelvin = int(source.get("kelvin", 3500) or 3500)
    color_ok = any(e.get("color", True) for e in entries)
    low, high = merge_kelvin_ranges(entries) if entries else (KELVIN_MIN, KELVIN_MAX)
    if sub is None:
        sub = (on_text(len(lit), len(entries), offline) if len(entries) != 1
               else ("Not responding" if offline else ("%d%%" % round(bri) if lit else "Off")))
    return {
        "title": title,
        "sub": sub,
        "serials": list(serials),
        "any_on": bool(lit),
        "brightness": bri,
        "hue": hue,
        "saturation": sat,
        "kelvin": kelvin,
        "kelvin_range": (low, high),
        "supports_color": color_ok,
        "mode": "color" if color_ok and lit and sat >= WHITE_SATURATION else "white",
        "rgb": light_rgb(source) if source else [1, 1, 1, 1],
    }


def to_switch_on(snapshot, serials):
    """Lights in ``serials`` that are off but answering: changing a colour,
    white or brightness switches these on, so the change can be seen."""
    bulbs = snapshot.get("bulbs") or {}
    return [s for s in serials if s in bulbs and not bulbs[s].get("power")
            and online(bulbs[s])]


# ── Scenes ──────────────────────────────────────────────────────────────────

def _room_of(bulbs, serial):
    return (bulbs.get(serial, {}).get("group") or "").strip()


def scene_live(applies, bulbs):
    """True when every light the scene sets already looks like it."""
    if not applies:
        return False
    for serial, hsbk, power in applies:
        entry = bulbs.get(serial)
        if entry is None or not online(entry):
            return False
        if bool(entry.get("power")) != bool(power):
            return False
        if not power:
            continue
        hue, sat, bri, kelvin = hsbk
        if abs((entry.get("brightness", 0) or 0) - bri) > U16 * 0.04:
            return False
        if sat > U16 * 0.05 or (entry.get("saturation", 0) or 0) > U16 * 0.05:
            d = abs((entry.get("hue", 0) or 0) - hue)
            if min(d, U16 - d) > U16 * 0.03:
                return False
            if abs((entry.get("saturation", 0) or 0) - sat) > U16 * 0.06:
                return False
        elif abs((entry.get("kelvin", 3500) or 3500) - kelvin) > 150:
            return False
    return True


def scene_card(scene, snapshot):
    bulbs = snapshot.get("bulbs") or {}
    try:
        applies, _unresolved = resolve_scene_states(scene, bulbs)
    except Exception:
        applies = []
    serials = [a[0] for a in applies]
    rooms = sorted({_room_of(bulbs, s) for s in serials if _room_of(bulbs, s)})
    if scene.get("source") == SOURCE_CLOUD:
        sub = "From the LIFX app"
    elif not serials:
        sub = "No lights found"
    elif len(rooms) == 1:
        sub = "%s, %s" % (rooms[0], plural(len(serials), "light"))
    else:
        sub = "%s, %s" % (plural(len(rooms), "room") if rooms else "Ungrouped",
                          plural(len(serials), "light"))
    colors = []
    for state in scene.get("states") or []:
        if state.get("power", True):
            colors.append(state_rgb(state))
        if len(colors) >= 3:
            break
    return {
        "id": scene.get("id"),
        "name": scene.get("name") or "Scene",
        "sub": sub,
        "colors": colors,
        "serials": serials,
        "live": scene_live(applies, bulbs),
        "local": scene.get("source") != SOURCE_CLOUD,
    }


def scene_cards(snapshot):
    return [scene_card(s, snapshot) for s in snapshot.get("scenes") or []]


def room_scenes(cards, serials, limit=3):
    """Scenes that only touch lights in this room (a room's strip)."""
    inside = set(serials)
    picked = [c for c in cards if c["serials"] and set(c["serials"]) <= inside]
    return picked[:limit]


def suggest_name(title, existing):
    """A free name for a new scene: 'Living Room', then 'Living Room 2'."""
    names = {(n or "").strip().lower() for n in existing}
    base = title if title and title != "All lights" else "Scene"
    if base.lower() not in names:
        return base
    n = 2
    while ("%s %d" % (base, n)).lower() in names:
        n += 1
    return "%s %d" % (base, n)


# ── Header ──────────────────────────────────────────────────────────────────

def status(snapshot):
    """(text, tone) for the header pill; tone is good, warn, danger or muted."""
    if not snapshot.get("enabled"):
        return "Off in Settings", "muted"
    if snapshot.get("error"):
        return str(snapshot["error"])[:40], "danger"
    bulbs = snapshot.get("bulbs") or {}
    if snapshot.get("scanning") and not bulbs:
        return "Looking for lights", "warn"
    if not bulbs:
        return "No lights found", "muted"
    lit = sum(1 for e in bulbs.values() if e.get("power") and online(e))
    return ("%d of %d on" % (lit, len(bulbs)) if lit else "All off"), ("good" if lit else "muted")
