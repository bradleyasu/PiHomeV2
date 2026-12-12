"""Pure model for the Home Assistant screen (board D): rooms, rows and actions.

No Kivy, so it is unit-tested headlessly (test_hamodel.py). The screen turns
``rows()`` into RecycleView data, so only the rows on screen are ever built.

Rooms come from Home Assistant areas (``meta``: entity_id -> {"area", "device",
"device_name"}, fetched once in the background and cached). Until that arrives
the screen still works: entities are grouped by kind instead.

A switch that shares its device with a media player (Sonos Loudness, Crossfade,
Night sound...) is a speaker setting, not a device: it is folded into one
"<speaker> settings" row under that speaker instead of filling the list.
"""

import re

from composites.HomeAssistant import quicktiles as qt

SUPPORTED = ("light", "switch", "input_boolean", "fan", "cover", "scene",
             "script", "climate", "media_player")

FAVORITES = "_favorites"
OTHER = "_other"
FAVORITES_NAME = "Favorites"
OTHER_NAME = "Other"

# Kind order inside a room: lights first, actions last.
_KIND_ORDER = {"light": 0, "climate": 1, "media_player": 2, "fan": 3, "switch": 4,
               "input_boolean": 4, "cover": 5, "scene": 6, "script": 6}

# Fallback grouping while areas are unknown (or HA has none).
_KIND_ROOMS = [("_k_lights", "Lights", ("light",)),
               ("_k_climate", "Climate", ("climate", "fan")),
               ("_k_media", "Media", ("media_player",)),
               ("_k_switches", "Switches", ("switch", "input_boolean")),
               ("_k_covers", "Covers", ("cover",)),
               ("_k_scenes", "Scenes", ("scene", "script"))]

# Domains "All off" turns off, and that count toward "N of M on".
TOGGLES = ("light", "switch", "input_boolean", "fan")

# The area template: one REST call returns every supported entity's area and device.
META_TEMPLATE = (
    "{% set ns = namespace(o={}) %}"
    "{% for s in states if s.domain in " + repr(list(SUPPORTED)) + " %}"
    "{% set ns.o = dict(ns.o, **{s.entity_id: [area_name(s.entity_id), "
    "device_id(s.entity_id), device_attr(s.entity_id, 'name')]}) %}"
    "{% endfor %}{{ ns.o | tojson }}"
)

ROW_DEVICE, ROW_SETTINGS = "device", "settings"


def domain_of(entity_id):
    return (entity_id or "").split(".", 1)[0]


def parse_meta(raw):
    """Template output ({eid: [area, device_id, device_name]}) -> meta dict."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for eid, v in raw.items():
        if isinstance(v, (list, tuple)) and len(v) >= 3:
            out[eid] = {"area": v[0] or None, "device": v[1] or None, "device_name": v[2] or None}
    return out


def clean_name(name, area):
    """Drop the room from the front of a name: 'Living Room Living Room Ceiling'
    in Living Room -> 'Ceiling'. Never returns an empty name."""
    name = (name or "").strip()
    if not area:
        return name
    pat = re.compile(r"^\s*" + re.escape(area.strip()) + r"\b[\s:-]*", re.IGNORECASE)
    out = name
    while True:
        nxt = pat.sub("", out, count=1)
        if nxt == out or not nxt.strip():
            break
        out = nxt
    return out.strip() or name


def _friendly(eid, state):
    attrs = (state or {}).get("attributes") or {}
    return attrs.get("friendly_name") or eid.split(".", 1)[-1].replace("_", " ").title()


def _settings_ids(states, meta):
    """Switches that share a device with a media player."""
    media_devices = {}
    for eid in states:
        if domain_of(eid) == "media_player":
            dev = (meta.get(eid) or {}).get("device")
            if dev:
                media_devices[dev] = eid
    out = {}
    for eid in states:
        if domain_of(eid) == "switch":
            dev = (meta.get(eid) or {}).get("device")
            if dev in media_devices:
                out[eid] = media_devices[dev]
    return out          # setting eid -> its media player eid


def _sort_key(eid, states, area):
    return (_KIND_ORDER.get(domain_of(eid), 9), clean_name(_friendly(eid, states.get(eid)), area).lower())


def build_rooms(states, meta=None, favorites=()):
    """[{"id", "name", "entities": [eid], "settings": {media_eid: [setting eids]}}].

    Favorites first (when any), then areas by name, then Other. Without meta,
    rooms are kinds (Lights, Media...)."""
    states = {e: s for e, s in (states or {}).items() if domain_of(e) in SUPPORTED}
    meta = meta or {}
    settings_of = _settings_ids(states, meta)
    rooms = []

    favs = [e for e in sorted(favorites or ()) if e in states]
    if favs:
        rooms.append({"id": FAVORITES, "name": FAVORITES_NAME,
                      "entities": sorted(favs, key=lambda e: _sort_key(e, states, None)),
                      "settings": {}})

    if meta:
        by_area = {}
        for eid in states:
            if eid in settings_of:
                continue
            area = (meta.get(eid) or {}).get("area")
            by_area.setdefault(area, []).append(eid)
        for area in sorted((a for a in by_area if a), key=str.lower):
            ents = sorted(by_area[area], key=lambda e: _sort_key(e, states, area))
            rooms.append({"id": "area:" + area, "name": area, "entities": ents,
                          "settings": _settings_for(ents, settings_of)})
        if by_area.get(None):
            ents = sorted(by_area[None], key=lambda e: _sort_key(e, states, None))
            rooms.append({"id": OTHER, "name": OTHER_NAME, "entities": ents,
                          "settings": _settings_for(ents, settings_of)})
    else:
        for rid, name, domains in _KIND_ROOMS:
            ents = sorted((e for e in states if domain_of(e) in domains),
                          key=lambda e: _sort_key(e, states, None))
            if ents:
                rooms.append({"id": rid, "name": name, "entities": ents, "settings": {}})
    return rooms


def _settings_for(entities, settings_of):
    out = {}
    for setting, media in settings_of.items():
        if media in entities:
            out.setdefault(media, []).append(setting)
    for media in out:
        out[media].sort()
    return out


def room_area(room):
    return room["name"] if room["id"].startswith("area:") else None


def device_model(eid, state, room, meta=None):
    """qt.tile plus the cleaned name and a sub line fit for a list row."""
    m = qt.tile(eid, state)
    area = room_area(room)
    m["name"] = clean_name(m["name"], area)
    if room["id"] == FAVORITES:
        where = ((meta or {}).get(eid) or {}).get("area")
        if where:
            m["name"] = clean_name(m["name"], where)
            m["sub"] = where
    elif m["domain"] in ("light", "switch", "input_boolean", "fan", "scene", "script"):
        m["sub"] = ""
    elif m["domain"] == "media_player" and m["sub"] == qt.KIND_LABEL["media_player"]:
        m["sub"] = ""                     # nothing playing: no title to show
    m["has_level"] = m["domain"] in ("light", "fan", "climate", "media_player") and \
        m["tone"] != qt.TONE_OFF_LINE and (m["level"] is not None or m["domain"] in ("light", "fan"))
    return m


def rows(room, states, meta=None, open_settings=()):
    """Row dicts for *room*: devices, with a settings row after each speaker that
    has settings (and the settings themselves when that row is open)."""
    out = []
    for eid in room["entities"]:
        out.append({"kind": ROW_DEVICE, "entity_id": eid,
                    "model": device_model(eid, states.get(eid), room, meta)})
        settings = room["settings"].get(eid)
        if settings:
            speaker = clean_name(_friendly(eid, states.get(eid)), room_area(room))
            is_open = eid in open_settings
            on = sum(1 for s in settings if (states.get(s) or {}).get("state") == "on")
            out.append({"kind": ROW_SETTINGS, "entity_id": eid, "open": is_open,
                        "title": "%s settings" % speaker, "count": len(settings), "on": on})
            if is_open:
                prefix = (meta or {}).get(eid, {}).get("device_name") or _friendly(eid, states.get(eid))
                for s in settings:
                    m = device_model(s, states.get(s), room, meta)
                    m["name"] = clean_name(clean_name(m["name"], prefix), room_area(room))
                    out.append({"kind": ROW_DEVICE, "entity_id": s, "model": m, "indent": True})
    return out


def summary(room, states):
    """'2 of 5 on', 'All off' or 'Nothing to switch'."""
    toggles = [e for e in room["entities"] if domain_of(e) in TOGGLES]
    if not toggles:
        return "%d device%s" % (len(room["entities"]), "" if len(room["entities"]) == 1 else "s")
    on = sum(1 for e in toggles if (states.get(e) or {}).get("state") == "on")
    return ("%d of %d on" % (on, len(toggles))) if on else "All off"


def on_count(room, states):
    return sum(1 for e in room["entities"]
               if domain_of(e) in TOGGLES and (states.get(e) or {}).get("state") == "on")


def all_off_targets(room, states):
    """Entities 'All off' turns off: toggles in the room that are on."""
    return [e for e in room["entities"]
            if domain_of(e) in TOGGLES and (states.get(e) or {}).get("state") == "on"]


def level_action(model, state, frac):
    """(service, data) to set the row's slider to *frac* (0..1), or None."""
    d = model["domain"]
    frac = max(0.0, min(1.0, float(frac)))
    attrs = (state or {}).get("attributes") or {}
    if model["tone"] == qt.TONE_OFF_LINE:
        return None
    if d == "light":
        pct = round(frac * 100)
        return ("turn_off", {}) if pct <= 0 else ("turn_on", {"brightness_pct": pct})
    if d == "fan":
        pct = round(frac * 100)
        return ("turn_off", {}) if pct <= 0 else ("set_percentage", {"percentage": pct})
    if d == "climate":
        lo, hi = qt._num(attrs.get("min_temp")), qt._num(attrs.get("max_temp"))
        if lo is None or hi is None or hi <= lo:
            return None
        step = qt._num(attrs.get("target_temp_step")) or 1.0
        t = lo + frac * (hi - lo)
        return ("set_temperature", {"temperature": round(round(t / step) * step, 1)})
    if d == "media_player":
        return ("volume_set", {"volume_level": round(frac, 2)})
    return None


def level_of(model):
    """The slider's position 0..1 for a row (0 when off)."""
    if model["domain"] in ("light", "fan") and not model["on"]:
        return 0.0
    return model["level"] if model["level"] is not None else 0.0
