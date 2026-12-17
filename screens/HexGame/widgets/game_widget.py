"""Home chip: whose turn it is in Hex (``hex.game``), or the last result and
this month's score between games. Hold it for both players, the board and the
score. Payload from ``hexmodel.chip`` (pure, tested)."""

from util.homewidgets import HomeWidgetProvider, STATUS_OK


def _hex():
    from screens.HexGame.hexmodel import HEX
    return HEX.load()


class GameWidget(HomeWidgetProvider):
    kind = "chip"

    def __init__(self):
        self._listening = False

    def status(self):
        return STATUS_OK

    def payload(self, game, sc, thinking):
        from screens.HexGame import hexmodel as hm
        return hm.panel(game, sc, thinking) if self.kind == "panel" else hm.chip(game, sc, thinking)

    def snapshot(self):
        st = _hex()
        return self.payload(st.game, st.score(), st.thinking)

    def sample(self):
        from screens.HexGame import hexmodel as hm
        return self.payload(hm.sample_game(), (4, 2), False)

    def on_visible(self):
        if not self._listening:
            _hex().add_listener(self.publish)
            self._listening = True
        self.publish()

    def on_hidden(self):
        if self._listening:
            _hex().remove_listener(self.publish)
            self._listening = False
