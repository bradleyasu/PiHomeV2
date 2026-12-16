"""Home panel: the thermostat (``ha.thermostat_panel``): the temperature inside
in big type, what it's doing, and Cooler / Warmer / mode buttons. Same entity,
presses and cadence as the chip (thermostat_widget.py); only the payload differs."""

from screens.HomeAssistantScreen.widgets.thermostat_widget import ThermostatWidget


class ThermostatPanel(ThermostatWidget):
    kind = "panel"
