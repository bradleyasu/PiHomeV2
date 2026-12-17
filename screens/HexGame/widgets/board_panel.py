"""Home panel: the Hex board itself, small (``hex.board``), with whose turn it
is. Hidden when no game is going. Same store and listener as the chip."""

from screens.HexGame.widgets.game_widget import GameWidget


class BoardPanel(GameWidget):
    kind = "panel"
