"""Home panel: the board's words, two quick messages and Clear.

Declared as ``vestaboard.panel`` (``size: panel``); see board_widget.py.
"""

from screens.Vestaboard.widgets.board_widget import BoardWidget


class PanelWidget(BoardWidget):
    kind = "panel"
