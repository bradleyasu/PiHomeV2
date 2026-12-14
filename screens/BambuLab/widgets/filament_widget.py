"""Home widget: the loaded spool; long-press shows every AMS spool.

Declared in ``screens/BambuLab/manifest.json`` as ``bambu.filament``. Same service
snapshot as the other printer chips; payload is ``filament_chip``.
"""

from screens.BambuLab.widgets.print_widget import PrintWidget, filament_chip


class FilamentWidget(PrintWidget):
    chip_fn = staticmethod(filament_chip)

    def sample(self):
        return {"key": "FILAMENT", "value": "PLA Matte", "lead": {"text": "2", "color": "#FFFFFF"},
                "rows": [{"lead": {"text": "1", "color": "#FFFFFF"}, "label": "Support for PLA",
                          "value": "190-230C"},
                         {"lead": {"text": "2", "color": "#FFFFFF"}, "label": "PLA Matte",
                          "value": "190-230C"},
                         {"lead": {"text": "3", "color": "#000000"}, "label": "PLA Matte",
                          "value": "190-230C"},
                         {"lead": {"text": "4", "color": "#8E8E8E"}, "label": "PETG Translucent",
                          "value": "230-260C"},
                         {"label": "AMS humidity", "value": "42%"}]}
