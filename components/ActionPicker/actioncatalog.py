"""Live choices for the action picker: reads HA favourites, the app list, the
sound bank and the kinds screens declare (util/screenactions.py). Every source
is imported lazily and a failure just gives an empty list, so a missing service
never breaks the picker."""

from components.ActionPicker import actionmodel as am
from util.phlog import PIHOME_LOGGER


def build(kind, exclude_app=None, messages=None, with_value=True):
    """Choices for one kind.

    ``exclude_app`` -- screen id to leave out of "Open an app" (the caller).
    ``messages``    -- (text, verb) pairs offered under "Show a message".
    ``with_value``  -- offer 'brightness from the number the trigger sends'.
    """
    try:
        if kind == am.KIND_HA:
            from composites.HomeAssistant.hadevicecard import load_ha_favorites
            from services.homeassistant.homeassistant import HOME_ASSISTANT
            states = getattr(HOME_ASSISTANT, "current_states", None) or []
            return am.ha_choices(load_ha_favorites(), states) + _climate_choices(states)
        if kind == am.KIND_APP:
            from composites.AppMenu import appmodel as menu
            apps = [(e.id, e.label, e.glyph) for e in
                    menu.menu_entries(list(menu.load_entries("./screens").values()))
                    if not e.requires_pin and e.id != exclude_app]
            return am.app_choices(apps)
        if kind == am.KIND_TIMER:
            return am.timer_choices()
        if kind == am.KIND_SCREEN:
            return am.screen_choices(with_value)
        if kind == am.KIND_SOUND:
            from services.audio.sfx import SFX
            return am.sound_choices(list(SFX.SOURCES.keys()))
        if kind == am.KIND_MESSAGE:
            return am.message_choices(messages)
        if kind == am.KIND_SETTINGS:
            from components.ActionPicker import settingsactions
            return settingsactions.choices()
        from util import screenactions
        if screenactions.has(kind):
            return screenactions.choices(kind)
    except Exception as e:
        PIHOME_LOGGER.error(f"ActionPicker: could not list {kind} actions: {e}")
    return []


# ── Event definitions (for follow-up rows) ──────────────────────────────────

_DEFINITIONS = {}


def definition(event_type):
    """That event's to_definition(), cached; {} when unknown. May be slow the
    first time (some definitions read live data): call it off the main thread."""
    if event_type in _DEFINITIONS:
        return _DEFINITIONS[event_type]
    out = {}
    try:
        from events.pihomeevent import PihomeEventFactory
        cls = PihomeEventFactory._load_event_objects().get(event_type)
        if cls is not None:
            out = PihomeEventFactory._dumb_init(cls).to_definition() or {}
    except Exception as e:
        PIHOME_LOGGER.error(f"ActionPicker: no definition for {event_type}: {e}")
    _DEFINITIONS[event_type] = out
    return out


def extras_for(event_type, done):
    """Call done(extras) on the main thread with the follow-up rows and switches
    for that event type (actionmodel.extras_of)."""
    if event_type in _DEFINITIONS:
        done(am.extras_of(_DEFINITIONS[event_type]))
        return
    import threading
    from kivy.clock import Clock

    def work():
        extras = am.extras_of(definition(event_type))
        Clock.schedule_once(lambda dt: done(extras), 0)
    threading.Thread(target=work, daemon=True, name="actionpicker-def").start()


def _climate_choices(states):
    """Set the thermostat, its modes and the water heater's modes (the same
    entities as the Home chips)."""
    try:
        from composites.HomeAssistant import climatemodel as cm
        from util.configuration import CONFIG
        if isinstance(states, list):
            states = {s.get("entity_id"): s for s in states if isinstance(s, dict)}
        thermostat = cm.pick(states, "climate", CONFIG.get("homeassistant", "thermostat", ""))
        water = cm.pick(states, "water_heater", CONFIG.get("homeassistant", "water_heater", ""))
        return [am.choice(label, verb, glyph, event, description, ask)
                for label, verb, glyph, event, description, ask in cm.choices(states, thermostat, water)]
    except Exception as e:
        PIHOME_LOGGER.error(f"Action picker: thermostat choices failed: {e}")
        return []
