"""One Home strip chip per Home Assistant favourite (``ha.fav.<entity_id>``).

Favourites are chosen at runtime (the star on the Home Assistant screen), so these
widgets can't be declared in a manifest. ``sync()`` registers a stat widget for
each favourite and unregisters the ones that were un-starred; it runs at boot
(``screens/HomeAssistantScreen/services/favwidgets.py``) and whenever the
favourites file is saved. Chip wording reuses the quick-controls tile model.
"""

from composites.HomeAssistant import quicktiles as qt

PREFIX = "ha.fav."
PRIORITY = 90                 # after the screens' own widgets in a default layout
SCREEN_ID = "_home_assistant_screen"
SCREEN_DIR = "HomeAssistantScreen"

_TONE = {qt.TONE_ON: "accent", qt.TONE_OFF: "default", qt.TONE_GOOD: "good",
         qt.TONE_WARN: "warn", qt.TONE_OFF_LINE: "default"}


def widget_id(entity_id):
    return PREFIX + entity_id


def plan(favourites, registered_ids):
    """(to_add, to_remove) entity/widget ids so the registry matches *favourites*."""
    have = {w for w in registered_ids if w.startswith(PREFIX)}
    want = {widget_id(e) for e in favourites}
    add = sorted(e for e in favourites if widget_id(e) not in have)
    remove = sorted(have - want)
    return add, remove


def payload(entity_id, state_dict):
    """Stat payload for one favourite: KEY = name, value = state (e.g. 80%)."""
    m = qt.tile(entity_id, state_dict)
    return {"key": m["name"].upper(), "value": m["state_text"] or "-", "tone": _TONE.get(m["tone"], "default")}


def _ha():
    from services.homeassistant.homeassistant import HOME_ASSISTANT
    return HOME_ASSISTANT


def _provider(entity_id):
    """A HomeWidgetProvider for one entity (built lazily: this module stays Kivy-free)."""
    from util.homewidgets import HomeWidgetProvider, STATUS_OFFLINE, STATUS_OK

    class _Fav(HomeWidgetProvider):
        def __init__(self):
            self.entity_id = entity_id
            self._listener = None

        def status(self):
            ha = _ha()
            if not getattr(ha, "ha_is_available", False) or entity_id not in ha.current_states:
                return STATUS_OFFLINE
            return STATUS_OK

        def snapshot(self):
            return payload(entity_id, _ha().current_states.get(entity_id))

        def sample(self):
            return payload(entity_id, _ha().current_states.get(entity_id) or {"state": "on"})

        def on_visible(self):
            from services.homeassistant.homeassistant import HomeAssistantListener
            if self._listener is None:
                self._listener = HomeAssistantListener(self._changed)
                _ha().add_listener(self._listener)
            self.publish()

        def on_hidden(self):
            if self._listener is not None:
                _ha().remove_listener(self._listener)
                self._listener = None

        def _changed(self, eid, _state, _data):
            if eid == entity_id:
                self.publish()            # thread-safe

    return _Fav()


def sync(favourites=None, registry=None):
    """Make the registry hold exactly one widget per favourite. Main thread."""
    from util.homewidgets import HOME_WIDGETS, WidgetEntry
    from composites.HomeAssistant.hadevicecard import load_ha_favorites
    registry = registry if registry is not None else HOME_WIDGETS
    favourites = set(favourites if favourites is not None else load_ha_favorites())
    add, remove = plan(favourites, [e.id for e in registry.list()])
    for wid in remove:
        registry.unregister(wid)
    states = getattr(_ha(), "current_states", {}) or {}
    for eid in add:
        name = qt.tile(eid, states.get(eid))["name"]
        registry.register(WidgetEntry(
            id=widget_id(eid), label=name, template="stat", provider=_provider(eid),
            description="Home Assistant favourite: state of " + eid, priority=PRIORITY,
            tap={"screen": SCREEN_ID}, screen_dir=SCREEN_DIR, screen_label="Home Assistant",
        ))
    return add, remove
