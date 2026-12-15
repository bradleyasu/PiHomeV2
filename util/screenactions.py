"""Screen actions: what a screen adds to the "Then" step of an automation.

The action picker (components/ActionPicker) offers a fixed set of kinds: Home
Assistant, Open an app, Timer, Screen, Play a sound, Show a message. A screen can
add a kind of its own, from its own directory, by declaring it in its manifest:

    "actions": {
        "provider": "actions",                       // module under screens/<Dir>/
        "label": "Speakers",                         // optional: the kind's name
        "types": ["speakers_set", "speakers_scene"]  // event types its choices send
    }

The provider module defines ``choices()``, returning the choices to offer, built
from live data when it has some:

    def choices():
        return [{"label": "Vinyl", "verb": "Run scene", "glyph": "album",
                 "event": {"type": "speakers_scene", "scene": "vinyl"},
                 "description": "Run the Vinyl scene"}]

A choice may add ``ask`` (a number typed on a keypad, see
components/ActionPicker/actionmodel.py ``clean_ask``), and optionally ``describe(event)``: a stored event of one of its types as a
short sentence ("Run the Vinyl scene"), or None to use the generic text. The
kind takes its icon and tint from the manifest's ``glyph`` and ``category``.

Kivy-free. Manifests are read once, on first use; providers are imported when
their choices are first asked for. A provider that raises gives no choices and
never breaks the picker. Disabled manifests are skipped.
"""

import glob
import importlib
import json

from util.phlog import PIHOME_LOGGER

CATEGORIES = ("devices", "media", "plan", "fun", "system")
MAX_CHOICES = 48

_KINDS = {}       # kind (the screen id) -> entry
_loaded = False


def reset(loaded=False):
    """Forget every registered kind (tests). ``loaded=True`` skips the manifest scan."""
    global _loaded
    _KINDS.clear()
    _loaded = loaded


def register(kind, label, glyph="bolt", category="system", types=(), provider=None,
             module=None):
    """Add a kind. ``provider`` is an object or module with ``choices()`` (and
    maybe ``describe``); ``module`` a dotted path imported on first use instead."""
    _KINDS[kind] = {
        "kind": kind, "label": str(label or kind), "glyph": glyph or "bolt",
        "category": category if category in CATEGORIES else "system",
        "types": tuple(t for t in (types or ()) if isinstance(t, str)),
        "provider": provider, "module": module,
    }


def load(pattern="./screens/*/manifest.json", force=False):
    """Register the actions every non-disabled manifest declares (once)."""
    global _loaded
    if _loaded and not force:
        return
    _loaded = True
    for path in sorted(glob.glob(pattern)):
        try:
            with open(path, "r") as f:
                manifest = json.load(f)
        except Exception as e:
            PIHOME_LOGGER.error(f"ScreenActions: failed to read {path}: {e}")
            continue
        decl = manifest.get("actions")
        if manifest.get("disabled") or not decl:
            continue
        screen_dir = path.replace("\\", "/").split("/")[-2]
        kind = manifest.get("id") or screen_dir
        if not isinstance(decl, dict) or not isinstance(decl.get("provider"), str):
            PIHOME_LOGGER.error(f"ScreenActions: '{screen_dir}' 'actions' needs a provider")
            continue
        types = decl.get("types") if isinstance(decl.get("types"), list) else []
        register(kind, decl.get("label") or manifest.get("label") or screen_dir,
                 manifest.get("glyph") or manifest.get("settingsIcon") or "bolt",
                 manifest.get("category"), types,
                 module=f"screens.{screen_dir}.{decl['provider']}")


def _entries():
    load()
    return list(_KINDS.values())


def kinds():
    """(kind, label, glyph, category) for every screen kind, in manifest order."""
    return [(e["kind"], e["label"], e["glyph"], e["category"]) for e in _entries()]


def has(kind):
    load()
    return kind in _KINDS


def _provider(entry):
    if entry["provider"] is None and entry["module"]:
        entry["provider"] = importlib.import_module(entry["module"])
    return entry["provider"]


def _clean(item, glyph):
    from components.ActionPicker.actionmodel import choice
    if not isinstance(item, dict):
        return None
    event = item.get("event")
    label = item.get("label")
    if not isinstance(event, dict) or not isinstance(event.get("type"), str) or not label:
        return None
    return choice(label, item.get("verb") or "", item.get("glyph") or glyph, dict(event),
                  item.get("description"), item.get("ask"))


def choices(kind):
    """That kind's choices, cleaned; [] when it is unknown or its provider fails."""
    load()
    entry = _KINDS.get(kind)
    if entry is None:
        return []
    try:
        raw = _provider(entry).choices() or []
    except Exception as e:
        PIHOME_LOGGER.error(f"ScreenActions: '{kind}' choices failed: {e}")
        return []
    out = [c for c in (_clean(item, entry["glyph"]) for item in raw) if c]
    return out[:MAX_CHOICES]


def kind_for_event(event):
    """The screen kind whose ``types`` include this event's type, or None."""
    etype = (event or {}).get("type") if isinstance(event, dict) else None
    if not etype:
        return None
    return next((e["kind"] for e in _entries() if etype in e["types"]), None)


def describe(event):
    """The owning provider's sentence for a stored event, or None."""
    kind = kind_for_event(event)
    if kind is None:
        return None
    entry = _KINDS[kind]
    try:
        fn = getattr(_provider(entry), "describe", None)
        text = fn(event) if fn else None
    except Exception as e:
        PIHOME_LOGGER.error(f"ScreenActions: '{kind}' describe failed: {e}")
        return None
    return text if isinstance(text, str) and text.strip() else None
