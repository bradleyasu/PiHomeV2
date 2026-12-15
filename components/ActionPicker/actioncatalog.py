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
            return am.ha_choices(load_ha_favorites(), states)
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
        from util import screenactions
        if screenactions.has(kind):
            return screenactions.choices(kind)
    except Exception as e:
        PIHOME_LOGGER.error(f"ActionPicker: could not list {kind} actions: {e}")
    return []
