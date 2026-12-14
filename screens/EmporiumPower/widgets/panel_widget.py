"""Home panel: the draw now, today and the bill, and what's using the most.

Declared in ``screens/EmporiumPower/manifest.json`` as ``emporia.panel``
(``"size": "panel"``). Same service snapshot as the chips; payload is ``panel_chip``.
"""

from screens.EmporiumPower.widgets.power_widget import PowerWidget, panel_chip


class PanelWidget(PowerWidget):
    chip_fn = staticmethod(panel_chip)

    def sample(self):
        return {"key": "POWER", "badge": {"text": "Live", "tone": "good"}, "hero": "1.35",
                "hero_unit": "kW", "title": "$5.06 today", "subtitle": "bill on track for ~$260",
                "rows": [{"lead": {"text": "59%"}, "label": "Kitchen Lights & Espresso",
                          "value": "797 W", "sub": "now"},
                         {"lead": {"text": "16%"}, "label": "Not on a circuit", "value": "212 W",
                          "sub": "now"},
                         {"lead": {"text": "TOP"}, "label": "Dishwasher / Disposal",
                          "value": "$1.32", "sub": "most today"}]}
