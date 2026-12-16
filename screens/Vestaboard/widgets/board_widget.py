"""Home widget: what the Vestaboard says, as a chip.

Declared as ``vestaboard.board``. Holding the chip lists the board's lines and
where they came from, with a button to clear it. The panel
(``vestaboard.panel``) shows the same with two quick messages as buttons.
Both read the service's copy of the board; the service already reads the board
once a minute, so a widget costs nothing more.
"""

from util.homewidgets import HomeWidgetProvider, STATUS_NEEDS_SETUP, STATUS_OFFLINE, STATUS_OK


def _service():
    from screens.Vestaboard.services.vb_service import VESTABOARD
    return VESTABOARD


class BoardWidget(HomeWidgetProvider):
    kind = "chip"

    def __init__(self):
        self._listening = False

    def status(self):
        svc = _service()
        if not svc.configured():
            return STATUS_NEEDS_SETUP
        return STATUS_OFFLINE if svc.error and not svc.grid else STATUS_OK

    def snapshot(self):
        from screens.Vestaboard import vbmodel as m
        svc = _service()
        if self.kind == "panel":
            return m.panel_payload(svc.grid, svc.source, svc.at, svc.quick, svc.configured(), svc.error)
        return m.chip_payload(svc.grid, svc.source, svc.at, svc.configured(), svc.error)

    def sample(self):
        from screens.Vestaboard import vbmodel as m
        return dict(m.SAMPLE_PANEL if self.kind == "panel" else m.SAMPLE_CHIP)

    def on_visible(self):
        if not self._listening:
            _service().add_listener(self.publish)
            self._listening = True
        self.publish()

    def on_hidden(self):
        if self._listening:
            _service().remove_listener(self.publish)
            self._listening = False

    def on_action(self, action_id):
        svc = _service()
        if action_id == "clear":
            svc.clear()
        elif action_id.startswith("quick:"):
            if svc.show_quick(action_id[6:]) is None:
                return False
        else:
            return False
        self.publish()
        return True
