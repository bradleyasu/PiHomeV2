"""One task in the Tasks list: icon tile, name and detail, time on the right.

Tapping a row selects it, which shows it in the big card on the left. Rows are
cheap and rebuilt on every refresh, so they hold display values only.
"""

from kivy.lang import Builder
from kivy.properties import BooleanProperty, ColorProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout

Builder.load_file("./screens/TaskManagerScreen/taskrow.kv")


class TaskRow(ButtonBehavior, BoxLayout):
    task_id = StringProperty("")
    name = StringProperty("")
    meta = StringProperty("")
    time_text = StringProperty("")
    glyph = StringProperty("")
    urgent = BooleanProperty(False)
    selected = BooleanProperty(False)

    tile_bg = ColorProperty([1, 1, 1, 0.08])
    tile_fg = ColorProperty([1, 1, 1, 0.7])
    surface = ColorProperty([1, 1, 1, 0.04])
    border = ColorProperty([1, 1, 1, 0.07])
    text_color = ColorProperty([1, 1, 1, 1])
    muted_color = ColorProperty([1, 1, 1, 0.6])
    danger = ColorProperty([1, 0.61, 0.56, 1])
