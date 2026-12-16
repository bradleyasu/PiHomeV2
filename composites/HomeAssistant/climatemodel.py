"""Thermostat and hot water on Home: which entities, and what the chips and the
panel say (pure, Kivy-free; tests in test_climatemodel.py).

The widgets live in screens/HomeAssistantScreen/widgets/; the Then choices are
added to the Home Assistant kind by components/ActionPicker/actioncatalog.py.
States are Home Assistant state dicts ({"state", "attributes"}), as cached by
HOME_ASSISTANT.current_states.
"""

OFFLINE = ("unavailable", "unknown", "", None)

MODE_NAMES = {"off": "Off", "heat": "Heat", "cool": "Cool", "heat_cool": "Auto", "auto": "Auto",
              "dry": "Dry", "fan_only": "Fan"}
MODE_GLYPHS = {"off": "power_settings_new", "heat": "whatshot", "cool": "ac_unit",
               "heat_cool": "thermostat", "auto": "thermostat", "dry": "water_drop",
               "fan_only": "air"}
ACTION_WORDS = {"heating": "Heating", "cooling": "Cooling", "drying": "Drying", "fan": "Fan on"}

WATER_NAMES = {"off": "Off", "eco": "Eco", "heat_pump": "Heat pump", "high_demand": "High demand",
               "electric": "Electric", "performance": "Performance", "gas": "Gas"}
WATER_CHOICES = ("eco", "heat_pump", "high_demand")      # offered as buttons, in this order


def _attrs(state):
    return (state or {}).get("attributes") or {} if isinstance(state, dict) else {}


def _num(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) else round(f, 1)


def fmt(value):
    n = _num(value)
    return "--" if n is None else str(n)


def online(state):
    return isinstance(state, dict) and state.get("state") not in OFFLINE


def name_of(entity_id, state, fallback):
    return _attrs(state).get("friendly_name") or fallback


# ── Which entity ────────────────────────────────────────────────────────────

def pick(states, domain, setting=""):
    """The entity to show: the one in settings if it exists, else the first online
    one of ``domain`` (by id), else the first at all. None when there are none."""
    states = states or {}
    setting = (setting or "").strip()
    if setting and setting in states:
        return setting
    ids = sorted(e for e in states if e.startswith(domain + "."))
    return next((e for e in ids if online(states[e])), ids[0] if ids else None)


def water_sensors(entity_id):
    """(available hot water %, running) entity ids a heat pump water heater's
    integration (Rheem EcoNet) adds next to it."""
    base = entity_id.split(".", 1)[-1]
    return "sensor.%s_available_hot_water" % base, "binary_sensor.%s_running" % base


# ── Thermostat ──────────────────────────────────────────────────────────────

def thermostat(state):
    """The bits every payload needs, as plain values."""
    a = _attrs(state)
    mode = (state or {}).get("state") if isinstance(state, dict) else None
    low, high = _num(a.get("target_temp_low")), _num(a.get("target_temp_high"))
    target = _num(a.get("temperature"))
    max_t = _num(a.get("max_temp"))
    return {
        "online": online(state), "mode": mode, "mode_name": MODE_NAMES.get(mode, str(mode or "").title()),
        "modes": [m for m in a.get("hvac_modes") or [] if isinstance(m, str)],
        "current": _num(a.get("current_temperature")), "target": target, "low": low, "high": high,
        "range": target is None and low is not None and high is not None,
        "min": _num(a.get("min_temp")), "max": max_t,
        "action": a.get("hvac_action"), "unit": "C" if max_t is not None and max_t < 50 else "F",
        "step": _num(a.get("target_temp_step")) or (0.5 if max_t is not None and max_t < 50 else 1),
    }


def target_text(t):
    """'74', '68-74', or '' when off / nothing set."""
    if t["mode"] == "off":
        return ""
    if t["range"]:
        return "%s-%s" % (fmt(t["low"]), fmt(t["high"]))
    return fmt(t["target"]) if t["target"] is not None else ""


def doing(t):
    """'Heating to 74', 'Cooling to 72', 'Heat, set to 74', 'Auto 68-74', 'Off'."""
    if not t["online"]:
        return "Offline"
    if t["mode"] == "off":
        return "Off"
    target = target_text(t)
    word = ACTION_WORDS.get(t["action"])
    if word and target:
        return "%s to %s" % (word, target)
    if t["range"]:
        return "%s %s" % (t["mode_name"], target)
    return "%s, set to %s" % (t["mode_name"], target) if target else t["mode_name"]


def chip_text(t):
    """After the temperature on the chip: 'set to 74', 'heating to 76', 'off'."""
    if not t["online"]:
        return ""
    if t["mode"] == "off":
        return "off"
    target = target_text(t)
    word = ACTION_WORDS.get(t["action"])
    if word and target:
        return "%s to %s" % (word.lower(), target)
    return ("set to %s" % target) if target else t["mode_name"].lower()


def thermostat_actions(t, labels=True):
    """Cooler / Warmer / mode buttons. ``labels`` False: round - and + (the panel,
    where three labelled buttons don't fit), the mode still named."""
    if not t["online"]:
        return []
    out = []
    if t["mode"] != "off" and (t["target"] is not None or t["range"]):
        out += [{"id": "down", "icon": "remove", "label": "Cooler"},
                {"id": "up", "icon": "add", "label": "Warmer"}]
        if not labels:
            for a in out:
                del a["label"]
    if len(t["modes"]) > 1:
        out.append({"id": "mode", "icon": MODE_GLYPHS.get(t["mode"], "thermostat"),
                    "label": t["mode_name"] or "Mode", "primary": t["mode"] == "off"})
    return out


def thermostat_rows(t, name):
    rows = [{"label": "Inside", "value": fmt(t["current"]) + " " + t["unit"]},
            {"label": "Mode", "value": t["mode_name"] or "--"}]
    if target_text(t):
        rows.append({"label": "Set to", "value": target_text(t) + " " + t["unit"]})
    if ACTION_WORDS.get(t["action"]):
        rows.append({"label": "Now", "value": ACTION_WORDS[t["action"]]})
    return rows


def thermostat_chip(state, name="Thermostat"):
    t = thermostat(state)
    if not t["online"]:
        return {"key": name.upper(), "value": "Offline", "tone": "default"}
    return {"key": name.upper(), "value": fmt(t["current"]), "unit": chip_text(t),
            "tone": "accent" if ACTION_WORDS.get(t["action"]) else "default",
            "rows": thermostat_rows(t, name), "actions": thermostat_actions(t)}


def thermostat_panel(state, name="Thermostat"):
    t = thermostat(state)
    if not t["online"]:
        return {"key": name.upper(), "title": "Offline", "empty": "The thermostat is offline"}
    out = {"key": name.upper(), "hero": fmt(t["current"]),
           "title": doing(t), "subtitle": "Degrees %s inside" % t["unit"],
           "actions": thermostat_actions(t, labels=False)}
    word = ACTION_WORDS.get(t["action"])
    if word:
        out["badge"] = {"text": word, "tone": "warn" if t["action"] == "heating" else "accent"}
    return out


def step(t, delta):
    """The service data for one Cooler/Warmer press, or None (off, at a limit).
    ``delta`` is in steps (+1 / -1), applied to the target (both ends of a range)."""
    d = delta * t["step"]

    def clamp(v):
        v = round((v + d) / t["step"]) * t["step"]
        if t["min"] is not None:
            v = max(t["min"], v)
        if t["max"] is not None:
            v = min(t["max"], v)
        return _num(v)
    if t["mode"] == "off" or not t["online"]:
        return None
    if t["range"]:
        low, high = clamp(t["low"]), clamp(t["high"])
        if (low, high) == (t["low"], t["high"]):
            return None
        return {"target_temp_low": low, "target_temp_high": high}
    if t["target"] is None:
        return None
    new = clamp(t["target"])
    return None if new == t["target"] else {"temperature": new}


def next_mode(t):
    """The mode a press on the mode button moves to (cycles hvac_modes)."""
    modes = t["modes"]
    if not modes:
        return None
    if t["mode"] not in modes:
        return modes[0]
    return modes[(modes.index(t["mode"]) + 1) % len(modes)]


def apply_guess(state, service, data):
    """A copy of ``state`` as it will be after the call: shown until HA confirms."""
    new = dict(state or {})
    attrs = dict(_attrs(state))
    if service == "set_hvac_mode":
        new["state"] = data.get("hvac_mode")
        attrs.pop("hvac_action", None)
    elif service == "set_operation_mode":
        new["state"] = data.get("operation_mode")
        attrs["operation_mode"] = data.get("operation_mode")
    else:
        attrs.update(data)
    new["attributes"] = attrs
    return new


# ── Hot water ───────────────────────────────────────────────────────────────

def water(state, available=None, running=None):
    a = _attrs(state)
    mode = a.get("operation_mode") or ((state or {}).get("state") if isinstance(state, dict) else None)
    pct = _num((available or {}).get("state")) if online(available) else None
    return {"online": online(state), "mode": mode, "mode_name": WATER_NAMES.get(mode, str(mode or "").replace("_", " ").capitalize()),
            "modes": [m for m in a.get("operation_list") or [] if isinstance(m, str)],
            "target": _num(a.get("temperature")), "available": pct,
            "running": (running or {}).get("state") == "on" if online(running) else None,
            "unit": "C" if (_num(a.get("max_temp")) or 100) < 80 else "F"}


def water_actions(w):
    if not w["online"]:
        return []
    return [{"id": "mode:" + m, "icon": "eco" if m == "eco" else "bolt" if m == "high_demand" else "water_drop",
             "label": WATER_NAMES[m]} for m in WATER_CHOICES if m in w["modes"] and m != w["mode"]][:3]


def water_chip(state, available=None, running=None, name="Hot water"):
    w = water(state, available, running)
    if not w["online"]:
        return {"key": name.upper(), "value": "Offline", "tone": "default"}
    rows = [{"label": "Mode", "value": w["mode_name"] or "--"}]
    if w["target"] is not None:
        rows.append({"label": "Set to", "value": fmt(w["target"]) + " " + w["unit"]})
    if w["available"] is not None:
        rows.append({"label": "Hot water left", "value": "%s%%" % fmt(w["available"])})
    if w["running"] is not None:
        rows.append({"label": "Heating now", "value": "Yes" if w["running"] else "No"})
    if w["available"] is not None:
        value, unit = "%s%%" % fmt(w["available"]), "left, " + w["mode_name"].lower()
    else:
        value, unit = fmt(w["target"]), w["unit"] + ", " + w["mode_name"].lower()
    tone = "warn" if w["available"] is not None and w["available"] < 25 else \
        "accent" if w["running"] else "default"
    return {"key": name.upper(), "value": value, "unit": unit, "tone": tone,
            "rows": rows, "actions": water_actions(w)}


# ── Then choices ────────────────────────────────────────────────────────────

def ha_event(entity_id, service, data=None):
    import json
    return {"type": "homeassistant", "entity_id": entity_id, "state": service,
            "data": json.dumps(data or {})}


def choices(states, thermostat_id=None, water_id=None):
    """(label, verb, glyph, event, description, ask) for the Home Assistant kind:
    set the thermostat (a number), its modes, and the water heater's modes."""
    out = []
    if thermostat_id and thermostat_id in (states or {}):
        st = states[thermostat_id]
        t = thermostat(st)
        name = name_of(thermostat_id, st, "Thermostat")
        if not t["range"]:
            low, high = t["min"] if t["min"] is not None else 50, t["max"] if t["max"] is not None else 90
            ask = {"field": "temperature", "title": name, "unit": t["unit"], "min": low, "max": high,
                   "label": "{n} " + t["unit"], "verb": "Set to",
                   "description": "Set %s to {n}" % name}
            out.append((name, "Set to", "thermostat", ha_event(thermostat_id, "set_temperature"),
                        "Set %s to a temperature" % name, ask))
        for m in t["modes"]:
            out.append((name, MODE_NAMES.get(m, m.title()), MODE_GLYPHS.get(m, "thermostat"),
                        ha_event(thermostat_id, "set_hvac_mode", {"hvac_mode": m}),
                        "Switch %s to %s" % (name, MODE_NAMES.get(m, m).lower()), None))
    if water_id and water_id in (states or {}):
        st = states[water_id]
        w = water(st)
        name = name_of(water_id, st, "Water heater")
        for m in w["modes"]:
            if m in WATER_NAMES:
                out.append((name, WATER_NAMES[m], "water_drop",
                            ha_event(water_id, "set_operation_mode", {"operation_mode": m}),
                            "Switch %s to %s" % (name, WATER_NAMES[m].lower()), None))
        # operation_list can repeat a mode
        seen, unique = set(), []
        for c in out:
            key = (c[3]["entity_id"], c[3]["state"], c[3]["data"])
            if key not in seen:
                seen.add(key)
                unique.append(c)
        out = unique
    return out


def describe(event, names=None):
    """A sentence for the thermostat / water heater services, or None."""
    import json
    service = event.get("state")
    if service not in ("set_temperature", "set_hvac_mode", "set_operation_mode"):
        return None
    entity = event.get("entity_id", "")
    name = (names or {}).get(entity) or entity.split(".", 1)[-1].replace("_", " ").capitalize()
    data = event.get("data")
    if isinstance(data, str):
        try:
            data = json.loads(data or "{}")
        except ValueError:
            data = {}
    data = dict(data or {})
    if event.get("temperature") is not None:
        data["temperature"] = event["temperature"]
    if service == "set_temperature":
        if data.get("temperature") is not None:
            return "Set %s to %s" % (name, fmt(data["temperature"]))
        if data.get("target_temp_low") is not None:
            return "Set %s to %s-%s" % (name, fmt(data["target_temp_low"]), fmt(data.get("target_temp_high")))
        return "Set %s" % name
    if service == "set_hvac_mode":
        m = data.get("hvac_mode")
        return "Switch %s to %s" % (name, MODE_NAMES.get(m, str(m)).lower())
    m = data.get("operation_mode")
    return "Switch %s to %s" % (name, WATER_NAMES.get(m, str(m)).lower())
