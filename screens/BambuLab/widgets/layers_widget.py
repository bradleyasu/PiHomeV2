"""Home widget: a print's layers and time left, with progress as segments.

Declared in ``screens/BambuLab/manifest.json`` as ``bambu.layers``. Same service
snapshot as the progress chip (``print_widget``); only the payload differs.
"""

from screens.BambuLab.widgets.print_widget import PrintWidget, layers_chip


class LayersWidget(PrintWidget):
    chip_fn = staticmethod(layers_chip)

    def sample(self):
        return {"key": "LAYER 148 / 240", "value": "1h 12m left", "total": 10, "done": 6, "active": True}
