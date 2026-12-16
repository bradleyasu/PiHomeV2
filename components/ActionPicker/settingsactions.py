"""The "Change a setting" kind of the action picker (Kivy-free).

Every on/off and choice setting a screen's manifest declares can be changed by
an automation, through the ``settings`` event; text and number settings only
when the setting opts in with ``"automate": true`` (most are addresses, keys
and tokens). A setting opts out with ``"automate": false``; the ``security``
section and secret settings are never offered.
"""

import json
import os

from components.ActionPicker import actionmodel as am

SECRET_WORDS = ("token", "password", "api_key", "access_code", "pin", "secret", "cookie", "csrf")
NEVER_SECTIONS = ("security",)
_CACHE = {}


def _secret(s):
    key = str(s.get("key", "")).lower()
    return bool(s.get("secret")) or any(w in key for w in SECRET_WORDS)


def offered(s):
    """Whether an automation may change this manifest setting."""
    if not isinstance(s, dict) or not s.get("section") or not s.get("key"):
        return False
    if s.get("section") in NEVER_SECTIONS or _secret(s) or s.get("automate") is False:
        return False
    kind = s.get("type")
    if kind in ("bool", "options"):
        return kind == "bool" or bool(s.get("options"))
    return kind in ("string", "numeric") and s.get("automate") is True


def values_of(s):
    """[(stored value, label)] for a bool or options setting."""
    if s.get("type") == "bool":
        labels = s.get("labels") if isinstance(s.get("labels"), list) and len(s["labels"]) == 2 \
            else ["On", "Off"]
        return [("1", am.ascii_text(labels[0])), ("0", am.ascii_text(labels[1]))]
    return [(str(o), am.ascii_text(o)) for o in s.get("options") or []]


def settings(manifests):
    """[setting dict + "screen"] in Settings order: General first, then by screen.
    ``manifests``: parsed manifest dicts."""
    rows = []
    for m in manifests:
        if not isinstance(m, dict) or m.get("disabled"):
            continue
        screen = am.ascii_text(m.get("settingsLabel") or m.get("label") or "")
        order = m.get("settingsIndex", 9999)
        for s in m.get("settings") or []:
            if offered(s):
                rows.append((order, screen.lower(), dict(s, screen=screen)))
    rows.sort(key=lambda r: (r[0], r[1]))
    seen, out = set(), []
    for _o, _n, s in rows:
        k = (s["section"], s["key"])
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out


def load(screens_dir="./screens"):
    """settings() of the manifests on disk, read once."""
    if "rows" not in _CACHE:
        manifests = []
        for name in sorted(os.listdir(screens_dir)):
            try:
                with open(os.path.join(screens_dir, name, "manifest.json")) as f:
                    manifests.append(json.load(f))
            except Exception:
                continue
        _CACHE["rows"] = settings(manifests)
    return _CACHE["rows"]


def _title(s):
    """The setting's name as it reads in "Turn ___ on": a screen's plain
    'Enabled' becomes the screen, a leading 'Enable'/'Use the' is dropped."""
    title = am.ascii_text(s.get("title") or s["key"])
    if title.lower() in ("enabled", "enable"):
        return s["screen"]
    if s.get("type") == "bool":
        for lead in ("Enable ", "Use the ", "Use "):
            if title.startswith(lead) and len(title) > len(lead):
                title = title[len(lead)].upper() + title[len(lead) + 1:]
                break
    return title


def choice_for(s):
    """One tile per setting; its value is asked when it's picked."""
    title = _title(s)
    event = {"type": "settings", "section": s["section"], "key": s["key"], "value": ""}
    if s.get("type") in ("bool", "options"):
        ask = {"field": "value", "kind": am.ASK_OPTION, "options": values_of(s),
               "title": title, "label": title, "verb": s["screen"], "show_value": True,
               "description": "Set " + title + " to {n}"}
    elif s.get("type") == "numeric":
        ask = {"field": "value", "title": title, "label": title, "verb": s["screen"], "show_value": True,
               "min": -1e9, "max": 1e9, "description": "Set " + title + " to {n}"}
    else:
        ask = {"field": "value", "kind": am.ASK_TEXT, "min": 0, "max": 200, "title": title,
               "label": title, "verb": s["screen"], "show_value": True,
               "description": "Set " + title + " to \"{n}\""}
    return am.choice(title, s["screen"], "settings", event, "Change " + title, ask=ask)


def choices(rows=None):
    return [choice_for(s) for s in (load() if rows is None else rows)]


def describe(event, rows=None):
    """'Set Wallpaper Source to Wallhaven', 'Turn Weather off'; None if unknown."""
    if not isinstance(event, dict) or event.get("type") != "settings":
        return None
    rows = load() if rows is None else rows
    s = next((r for r in rows if r["section"] == event.get("section")
              and r["key"] == event.get("key")), None)
    value = event.get("value")
    if isinstance(value, bool):
        value = "1" if value else "0"
    value = am.ascii_text("" if value is None else value)
    if s is None:
        return "Set %s.%s to %s" % (event.get("section"), event.get("key"), value)
    title = _title(s)
    if s.get("type") == "bool" and not s.get("labels"):
        return "Turn %s %s" % (title, "on" if value in ("1", "true", "True") else "off")
    for v, label in values_of(s) if s.get("type") in ("bool", "options") else []:
        if v == value:
            return "Set %s to %s" % (title, label)
    if s.get("type") == "string":
        return "Set %s to \"%s\"" % (title, value)
    return "Set %s to %s" % (title, value)
