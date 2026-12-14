"""Home widget (wide): the running print from start to finish, on a timeline.

Declared in ``screens/BambuLab/manifest.json`` as ``bambu.finish``. Same service
snapshot as the other printer chips; payload is ``finish_chip``.
"""

from screens.BambuLab.widgets.print_widget import PrintWidget, finish_chip


class FinishWidget(PrintWidget):
    def snapshot(self):
        svc = self._service()
        return finish_chip(svc.get_snapshot() or {}, svc.job_started)

    def sample(self):
        return {"key": "PRINT - DONE 3:42 PM", "value": "1h 12m left", "tone": "good",
                "note": "Planter base", "range": [0, 134], "shade": 62, "ticks": 4,
                "marks": [{"at": 0, "label": "1:20"}, {"at": 62, "label": "46%", "tone": "good"},
                          {"at": 134, "label": "3:42"}]}
