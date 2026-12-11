"""Pure model for the Home Assistant quick controls sheet (no Kivy).

``tile(entity_id, state_dict)`` turns an HA state into what a tile shows;
``tap_action`` / ``knob_action`` decide which HA service a tap or a knob turn
calls. Kept Kivy-free so the rules (notably: a tap never unlocks a lock) are
unit-tested headlessly: test_quicktiles.py.
"""

MAX_TILES = 8

GLYPHS = {
    "light": "\ue0f0",          # lightbulb
    "switch": "\ue8ac",         # power_settings_new
    "input_boolean": "\ue8ac",
    "fan": "\uefd8",            # air
    "cover": "\uf011",          # garage
    "lock": "\ue897",           # lock
    "climate": "\ue1ff",        # device_thermostat
    "scene": "\ue02c",          # movie
    "script": "\ue02c",
    "media_player": "\ue405",   # music_note
}
GLYPH_UNLOCKED = "\ue898"       # lock_open
GLYPH_OTHER = "\ue51e"          # sensors

KIND_LABEL = {
    "light": "Light", "switch": "Switch", "input_boolean": "Toggle", "fan": "Fan",
    "cover": "Cover", "lock": "Lock", "climate": "Climate", "scene": "Scene",
    "script": "Script", "media_player": "Media",
}

ON_STATES = ("on", "open", "opening", "playing", "unlocked", "heat", "cool", "heat_cool", "auto", "dry", "fan_only")
UNAVAILABLE = ("unavailable", "unknown", "", None)

# Tones: how the tile is tinted. "good" = locked/secure (green), "warn" = an
# unlocked lock or open cover, "accent" = on, "default" = off/idle.
TONE_ON, TONE_OFF, TONE_GOOD, TONE_WARN, TONE_OFF_LINE = "accent", "default", "good", "warn", "offline"


def domain_of(entity_id):
    return (entity_id or "").split(".", 1)[0]


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _deg(value):
    v = _num(value)
    return "--°" if v is None else "%d°" % round(v)


def tile(entity_id, state_dict):
    """Display model: name, sub, state_text, glyph, tone, on, level (0-1 or None)."""
    domain = domain_of(entity_id)
    state_dict = state_dict or {}
    state = state_dict.get("state")
    attrs = state_dict.get("attributes") or {}
    name = attrs.get("friendly_name") or entity_id.split(".", 1)[-1].replace("_", " ").title()
    out = {
        "entity_id": entity_id, "domain": domain, "name": name,
        "sub": KIND_LABEL.get(domain, domain.replace("_", " ").title()),
        "glyph": GLYPHS.get(domain, GLYPH_OTHER), "state_text": str(state or "").title(),
        "tone": TONE_OFF, "on": False, "level": None,
    }
    if state in UNAVAILABLE:
        out.update(state_text="Offline", tone=TONE_OFF_LINE)
        return out
    on = state in ON_STATES
    out["on"] = on
    out["tone"] = TONE_ON if on else TONE_OFF

    if domain == "light":
        b = _num(attrs.get("brightness"))
        if on and b is not None:
            pct = max(1, round(b / 255.0 * 100))
            out.update(state_text="%d%%" % pct, level=pct / 100.0)
        else:
            out["state_text"] = "On" if on else "Off"
    elif domain == "fan":
        pct = _num(attrs.get("percentage"))
        out["state_text"] = ("%d%%" % pct) if (on and pct) else ("On" if on else "Off")
        if on and pct is not None:
            out["level"] = pct / 100.0
    elif domain == "lock":
        locked = state == "locked"
        out.update(state_text=state.title(), on=not locked,
                   tone=TONE_GOOD if locked else TONE_WARN,
                   glyph=GLYPHS["lock"] if locked else GLYPH_UNLOCKED)
    elif domain == "cover":
        pos = _num(attrs.get("current_position"))
        out["tone"] = TONE_WARN if on else TONE_OFF
        if pos is not None:
            out["level"] = pos / 100.0
    elif domain == "climate":
        target = attrs.get("temperature")
        current = attrs.get("current_temperature")
        action = attrs.get("hvac_action")
        out["state_text"] = _deg(target) if target is not None else str(state).title()
        bits = [str(action).replace("_", " ").title()] if action and action != "off" else [str(state).replace("_", " ").title()]
        if current is not None:
            bits.append("now " + _deg(current))
        out["sub"] = " · ".join(bits)
        lo, hi, t = _num(attrs.get("min_temp")), _num(attrs.get("max_temp")), _num(target)
        if on and None not in (lo, hi, t) and hi > lo:
            out["level"] = max(0.0, min(1.0, (t - lo) / (hi - lo)))
    elif domain in ("scene", "script"):
        out.update(state_text="Run", tone=TONE_ON, on=False)
    elif domain == "media_player":
        vol = _num(attrs.get("volume_level"))
        title = attrs.get("media_title")
        if title:
            out["sub"] = title
        if on and vol is not None:
            out["level"] = vol
    else:
        out["state_text"] = "On" if on else "Off" if state in ("on", "off") else str(state).title()
    return out


def tap_action(model):
    """(service, data) a tap sends, or None. A tap locks but never unlocks."""
    d, state_on = model["domain"], model["on"]
    if model["tone"] == TONE_OFF_LINE:
        return None
    if d in ("light", "switch", "input_boolean", "fan"):
        return ("turn_off" if state_on else "turn_on", {})
    if d in ("scene", "script"):
        return ("turn_on", {})
    if d == "lock":
        return ("lock", {}) if state_on else None      # unlocked -> lock; locked -> hold for details
    if d == "cover":
        return ("close_cover" if state_on else "open_cover", {})
    if d == "media_player":
        return ("media_play_pause", {})
    if d == "climate":
        return ("turn_off" if state_on else "turn_on", {})
    return None


def knob_action(model, state_dict, direction):
    """(service, data) for one knob detent on the selected tile, or None."""
    d = model["domain"]
    attrs = (state_dict or {}).get("attributes") or {}
    if model["tone"] == TONE_OFF_LINE:
        return None
    if d == "light":
        pct = (model["level"] or 0) * 100 if model["on"] else 0
        new = max(0, min(100, round(pct + 5 * direction)))
        if new <= 0:
            return ("turn_off", {}) if model["on"] else None
        return ("turn_on", {"brightness_pct": new})
    if d == "fan":
        pct = (model["level"] or 0) * 100 if model["on"] else 0
        new = max(0, min(100, round(pct + 10 * direction)))
        return ("turn_off", {}) if new <= 0 else ("set_percentage", {"percentage": new})
    if d == "climate":
        t = _num(attrs.get("temperature"))
        if t is None:
            return None
        step = _num(attrs.get("target_temp_step")) or 1.0
        lo, hi = _num(attrs.get("min_temp")), _num(attrs.get("max_temp"))
        new = t + step * direction
        if lo is not None:
            new = max(lo, new)
        if hi is not None:
            new = min(hi, new)
        return ("set_temperature", {"temperature": round(new, 1)})
    if d == "media_player":
        v = _num(attrs.get("volume_level"))
        if v is None:
            return None
        return ("volume_set", {"volume_level": round(max(0.0, min(1.0, v + 0.05 * direction)), 2)})
    return None


def apply_optimistic(model, state_dict, service, data):
    """A copy of state_dict as it should look after the call, so the tile reacts
    instantly instead of waiting for HA's state_changed echo."""
    new = {"state": (state_dict or {}).get("state"), "attributes": dict((state_dict or {}).get("attributes") or {})}
    a = new["attributes"]
    if service == "turn_on":
        new["state"] = "on" if model["domain"] not in ("climate",) else new["state"]
        if "brightness_pct" in data:
            a["brightness"] = round(data["brightness_pct"] / 100.0 * 255)
    elif service == "turn_off":
        new["state"] = "off"
    elif service == "lock":
        new["state"] = "locking"
    elif service == "open_cover":
        new["state"] = "opening"
    elif service == "close_cover":
        new["state"] = "closing"
    elif service == "set_percentage":
        new["state"], a["percentage"] = "on", data["percentage"]
    elif service == "set_temperature":
        a["temperature"] = data["temperature"]
    elif service == "volume_set":
        a["volume_level"] = data["volume_level"]
    return new
