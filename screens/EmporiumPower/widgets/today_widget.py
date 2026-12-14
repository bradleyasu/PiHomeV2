"""Home widget: what today has cost so far; long-press lists where it went.

Declared in ``screens/EmporiumPower/manifest.json`` as ``emporia.today``. Same
service snapshot as the "Power now" chip; payload is ``today_chip``.
"""

from screens.EmporiumPower.widgets.power_widget import PowerWidget, today_chip


class TodayWidget(PowerWidget):
    chip_fn = staticmethod(today_chip)

    def sample(self):
        return {"key": "TODAY", "value": "$5.06", "unit": "so far",
                "rows": [{"label": "Used so far", "value": "18.4 kWh"},
                         {"label": "A usual day by now", "value": "15.1 kWh"},
                         {"label": "Dishwasher / Disposal", "value": "$1.32"},
                         {"label": "Heated Floors 2nd bath", "value": "$0.64"}]}
