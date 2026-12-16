"""AirPlay automations: when AirPlay starts or stops playing, run an event.

Once "react listeners" in airplay_listeners.pihome; now a RuleStore
(cache/airplay_rules.json) with on/off, Wait between runs and a last-run time.
The old file is read in once and renamed ``.migrated``. Kivy-free; tests in
services/airplay/test_airplayrules.py.
"""

import json
import os

from util.phlog import PIHOME_LOGGER
from util.rulestore import RuleStore

TRIGGERS = {"on_start": "Starts playing", "on_stop": "Stops playing"}
LEGACY_FILE = "airplay_listeners.pihome"


def describe(rule):
    return "AirPlay " + {"on_start": "starts playing", "on_stop": "stops playing"}.get(
        rule.get("trigger"), "changes")


def validate(rule):
    if not isinstance(rule.get("event"), dict) and isinstance(rule.get("action"), dict):
        rule["event"] = rule.pop("action")
    rule.pop("action", None)
    if rule.get("trigger") not in TRIGGERS:
        return "trigger must be 'on_start' or 'on_stop'"
    return None


def migrate(store, legacy_path=LEGACY_FILE):
    if not os.path.exists(legacy_path):
        return 0
    try:
        with open(legacy_path) as f:
            old = json.load(f) or []
    except Exception as e:
        PIHOME_LOGGER.error(f"AirPlay rules: could not read {legacy_path}: {e}")
        return 0
    moved = 0
    for item in old if isinstance(old, list) else []:
        if not isinstance(item, dict) or store.get(str(item.get("id") or "")):
            continue
        resp = store.upsert({"id": item.get("id"), "trigger": item.get("trigger"),
                             "event": item.get("action"), "cooldown": 0}, validate=validate)
        if resp["code"] == 200:
            moved += 1
    try:
        os.replace(legacy_path, legacy_path + ".migrated")
    except OSError as e:
        PIHOME_LOGGER.error(f"AirPlay rules: could not rename {legacy_path}: {e}")
    PIHOME_LOGGER.info(f"AirPlay rules: moved {moved} listener(s) from {legacy_path}")
    return moved


def make_store(path="cache/airplay_rules.json", legacy_path=LEGACY_FILE, register=True):
    store = RuleStore(
        key="airplay", label="AirPlay", path=path, describe=describe,
        create_event="airplay_react", icon="airplay", category="media", register=register,
        examples=[{"trigger": "on_start", "event": {"type": "brightness", "level": 100}}],
    )
    migrate(store, legacy_path)
    return store


AIRPLAY_RULES = make_store()
