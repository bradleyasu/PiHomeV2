"""Home widget: the water heater (``ha.hotwater``): hot water left (or what it's
set to) and its mode. Holding it opens a peek with the details and buttons for
the other modes (Eco, Heat pump, High demand). The water heater is the one in
Settings (``[homeassistant] water_heater``), else the first online one."""

from screens.HomeAssistantScreen.widgets.thermostat_widget import HAClimateWidget, _cm, _ha


class HotWaterWidget(HAClimateWidget):
    domain = "water_heater"
    setting_key = "water_heater"

    def watched(self, entity_id):
        return {entity_id, *_cm().water_sensors(entity_id)}

    def payload(self, entity_id):
        cm = _cm()
        states = getattr(_ha(), "current_states", {}) or {}
        state = self.state(entity_id)
        available, running = cm.water_sensors(entity_id)
        return cm.water_chip(state, states.get(available), states.get(running))

    def snapshot(self):
        entity_id = self.entity_id()
        if not entity_id:
            return {"key": "HOT WATER", "value": "None found"}
        return self.payload(entity_id)

    def sample(self):
        return _cm().water_chip({"state": "eco", "attributes": {"operation_mode": "eco", "temperature": 124,
                                                                "max_temp": 140, "operation_list": ["off", "eco", "heat_pump", "high_demand"]}},
                                {"state": "84"}, {"state": "off"})

    def on_action(self, action_id):
        entity_id = self.entity_id()
        if not entity_id or not str(action_id).startswith("mode:"):
            return False
        self.call(entity_id, "set_operation_mode", {"operation_mode": action_id.split(":", 1)[1]})
        return True
