"""Home panel: how soon the next event is, what and where, and the three after.

Declared as ``calendar.panel`` (``size: panel``). Hides itself when nothing is
coming up this week, so Home keeps the wallpaper bare.
"""

from screens.Calendar.widgets.next_event import NextEventWidget


class PanelWidget(NextEventWidget):
    kind = "panel"
