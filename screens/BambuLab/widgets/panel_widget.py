"""Home panel: the print while it runs, else the last print and the AMS spools.

Declared in ``screens/BambuLab/manifest.json`` as ``bambu.panel`` (``"size": "panel"``).
Same service snapshot and listener as the chips; payload is ``panel_chip``.
"""

from screens.BambuLab.widgets.print_widget import PrintWidget, panel_chip


class PanelWidget(PrintWidget):
    def snapshot(self):
        svc = self._service()
        return panel_chip(svc.get_snapshot() or {}, svc.history, svc.model, svc.job_started)

    def sample(self):
        return {"key": "X1-CARBON", "tone": "good", "badge": {"text": "Printing", "tone": "good"},
                "hero": "46%", "title": "Planter base, 3 parts",
                "subtitle": "1h 12m left, done 3:42",
                "track": {"stops": 5, "at": 1.84, "left": "Layer 142 of 310", "right": "Done"},
                "rows": [{"lead": {"text": "2", "color": "#FFFFFF"}, "label": "PLA Matte",
                          "value": "Loaded"},
                         {"label": "Nozzle", "value": "220C", "sub": "of 220C"},
                         {"label": "Bed", "value": "64C", "sub": "of 65C"}]}
