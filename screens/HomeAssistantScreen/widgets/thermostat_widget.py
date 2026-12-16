"""Home widget: the thermostat, as a chip (``ha.thermostat``).

Holding it opens a peek with the temperature inside, the mode and what it's set
to, and Cooler / Warmer / mode buttons. Presses show at once; Cooler and Warmer
presses in a row are sent as one call once they stop. Payloads come from
composites/HomeAssistant/climatemodel.py. The thermostat is the one named in
Settings (``[homeassistant] thermostat``), else the first one Home Assistant has.
"""

import threading
import time

from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OFFLINE, STATUS_OK

SEND_AFTER_S = 1.2       # Cooler/Warmer presses closer than this are sent as one
GUESS_S = 8.0            # how long a press's guessed state wins over HA's cache


# Shared by every instance (the chip and the panel show the same thermostat):
# entity id -> (guessed state, expires), and the widgets to redraw on a press.
_GUESSES = {}
_LIVE = set()


def _ha():
    from services.homeassistant.homeassistant import HOME_ASSISTANT
    return HOME_ASSISTANT


def _cm():
    from composites.HomeAssistant import climatemodel
    return climatemodel


def setting(key):
    from util.configuration import CONFIG
    return CONFIG.get("homeassistant", key, "")


class HAClimateWidget(HomeWidgetProvider):
    """Listens to Home Assistant for its entities; keeps a guessed state after a press."""
    domain = "climate"
    setting_key = "thermostat"

    def __init__(self):
        self._listener = None
        self._pending = None          # (entity, service, data) waiting to be sent
        self._timer = None

    # ── entities ──
    def entity_id(self):
        return _cm().pick(getattr(_ha(), "current_states", {}) or {}, self.domain, setting(self.setting_key))

    def watched(self, entity_id):
        return {entity_id}

    def state(self, entity_id=None):
        entity_id = entity_id or self.entity_id()
        g = _GUESSES.get(entity_id)
        if g is not None:
            if time.monotonic() < g[1]:
                return g[0]
            _GUESSES.pop(entity_id, None)
        return (getattr(_ha(), "current_states", {}) or {}).get(entity_id)

    def status(self):
        ha = _ha()
        if not getattr(ha, "ha_is_available", False):
            return STATUS_NEEDS_SETUP
        if not ha.current_states:
            return STATUS_OFFLINE
        return STATUS_OK if self.entity_id() else STATUS_OFFLINE

    # ── listening ──
    def on_visible(self):
        from services.homeassistant.homeassistant import HomeAssistantListener
        if self._listener is None:
            self._listener = HomeAssistantListener(self._changed)
            _ha().add_listener(self._listener)
        _LIVE.add(self)
        self.publish()

    def on_hidden(self):
        _LIVE.discard(self)
        if self._listener is not None:
            _ha().remove_listener(self._listener)
            self._listener = None

    def _changed(self, eid, _state, _data):
        entity_id = self.entity_id()
        if entity_id and eid in self.watched(entity_id):
            if eid == entity_id and self._pending is None:
                _GUESSES.pop(eid, None)   # HA has spoken
            self.publish()

    # ── presses ──
    def call(self, entity_id, service, data, delay=0.0):
        """Show the result now; send it (after ``delay``, replacing a waiting one)."""
        _GUESSES[entity_id] = (_cm().apply_guess(self.state(entity_id), service, data),
                               time.monotonic() + GUESS_S + delay)
        self._redraw()
        self._pending = (entity_id, service, dict(data))
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(delay, self._send)
        self._timer.daemon = True
        self._timer.start()

    def _send(self):
        pending, self._pending = self._pending, None
        if pending is None:
            return
        entity_id, service, data = pending
        ok = False
        try:
            r = _ha().update_service(entity_id.split(".", 1)[0], service, entity_id, data)
            ok = r is not None and getattr(r, "status_code", 500) < 300
        except Exception as e:
            from util.phlog import PIHOME_LOGGER
            PIHOME_LOGGER.error(f"HA {self.domain} widget: {service} failed: {e}")
        if not ok:
            _GUESSES.pop(entity_id, None)
            from util.helpers import toast
            toast("Home Assistant didn't take that", "error", 3)
        self._redraw()

    def _redraw(self):
        self.publish()
        for other in list(_LIVE):
            if other is not self:
                other.publish()


class ThermostatWidget(HAClimateWidget):
    kind = "chip"

    def payload(self, state, entity_id):
        cm = _cm()
        name = cm.name_of(entity_id, state, "Thermostat")
        return cm.thermostat_panel(state, name) if self.kind == "panel" else cm.thermostat_chip(state, name)

    def snapshot(self):
        entity_id = self.entity_id()
        if not entity_id:
            return {"key": "THERMOSTAT", "value": "None found", "empty": "No thermostat in Home Assistant"}
        return self.payload(self.state(entity_id), entity_id)

    def sample(self):
        state = {"state": "heat", "attributes": {"friendly_name": "Thermostat", "current_temperature": 71,
                                                 "temperature": 72, "hvac_action": "heating", "min_temp": 59,
                                                 "max_temp": 87, "hvac_modes": ["off", "heat", "cool", "heat_cool"]}}
        return self.payload(state, "climate.thermostat")

    def on_action(self, action_id):
        cm = _cm()
        entity_id = self.entity_id()
        if not entity_id:
            return False
        t = cm.thermostat(self.state(entity_id))
        if action_id in ("up", "down"):
            data = cm.step(t, 1 if action_id == "up" else -1)
            if data:
                self.call(entity_id, "set_temperature", data, SEND_AFTER_S)
            return True
        if action_id == "mode":
            mode = cm.next_mode(t)
            if mode:
                self.call(entity_id, "set_hvac_mode", {"hvac_mode": mode}, SEND_AFTER_S)
            return True
        return False

PROVIDER = ThermostatWidget()
