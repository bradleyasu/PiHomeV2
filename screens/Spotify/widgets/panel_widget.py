"""Home panel: the cover, song, artist, progress and the next two songs.

Declared as ``spotify.panel`` (``size: panel``). Hides when nothing is playing,
or after a song has sat paused a while. Same service and cadence as the chip
(``playing_widget``); only the payload differs.
"""

from screens.Spotify.widgets.playing_widget import PlayingWidget


class PanelWidget(PlayingWidget):
    kind = "panel"
