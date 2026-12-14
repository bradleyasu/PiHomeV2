"""Home widget: this bill so far and where it's heading, with the bar showing how
far through the billing cycle we are.

Declared in ``screens/EmporiumPower/manifest.json`` as ``emporia.bill``. Same
service snapshot as the "Power now" chip; payload is ``bill_chip``.
"""

from screens.EmporiumPower.widgets.power_widget import PowerWidget, bill_chip


class BillWidget(PowerWidget):
    chip_fn = staticmethod(bill_chip)

    def sample(self):
        return {"key": "THIS BILL", "percent": 45, "caption": "$118 of ~$260",
                "rows": [{"label": "So far", "value": "$118"},
                         {"label": "On track for", "value": "~$260"},
                         {"label": "Day 14 of 31", "value": "ends Dec 31"},
                         {"label": "Dishwasher / Disposal", "value": "$23.34"}]}
