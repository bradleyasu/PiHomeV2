"""Home widget (wide): the last hour of whole-home power, as bars.

Declared in ``screens/EmporiumPower/manifest.json`` as ``emporia.history``. Same
service snapshot as the "Power now" chip (``power_widget``); the hour of readings
is kept by ``emporia_service``, so it fills in over the first hour after a restart.
"""

from screens.EmporiumPower.widgets.power_widget import PowerWidget, history_chip


class HistoryWidget(PowerWidget):
    chip_fn = staticmethod(history_chip)

    def sample(self):
        return {"key": "WHOLE HOME - LAST HOUR", "value": "6.4 kW",
                "bars": [1.1, 1.2, 1.0, 1.3, 1.9, 2.0, 1.6, 1.5, 1.7, 2.4, 2.5, 2.1, 2.0, 2.3,
                         2.5, 2.6, 2.4, 2.5, 2.6, 3.6]}
