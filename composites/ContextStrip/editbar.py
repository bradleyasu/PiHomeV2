"""Edit-mode header for the Home screen: layout tabs, a hint and Done.

Added to Home only while editing (and removed after), so it never sits hidden on
top of the wallpaper swallowing touches. Home owns what the callbacks do.
"""

from kivy.lang import Builder
from kivy.properties import BooleanProperty, ColorProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label

from services.homelayout.homelayout import MODE_LABELS, MODES
from theme.theme import Theme

Builder.load_file("./composites/ContextStrip/editbar.kv")


class EditTab(ButtonBehavior, Label):
    mode = StringProperty("")
    edit_mode = StringProperty("")      # tab being edited
    live_mode = StringProperty("")      # mode on screen right now
    accent_color = ColorProperty([1, 1, 1, 1])


class EditDone(ButtonBehavior, Label):
    accent_color = ColorProperty([1, 1, 1, 1])
    focused = BooleanProperty(False)        # knob focus


class EditBar(BoxLayout):
    edit_mode = StringProperty("default")
    live_mode = StringProperty("default")
    hint = StringProperty("Drag to reorder  -  tap a chip to swap it")
    accent_color = ColorProperty(Theme().get_color(Theme().ACCENT_PRIMARY))

    def __init__(self, on_tab, on_done, **kwargs):
        super().__init__(**kwargs)
        self._on_tab, self._on_done = on_tab, on_done
        self._tabs = []
        for mode in MODES:
            tab = EditTab(mode=mode, text=MODE_LABELS[mode])
            tab.bind(on_release=lambda t: self._on_tab(t.mode))
            self.ids.tabs.add_widget(tab)
            self._tabs.append(tab)
        self.ids.done.bind(on_release=lambda *_: self._on_done())
        self._sync()
        self.bind(edit_mode=self._sync, live_mode=self._sync, accent_color=self._sync)

    def on_touch_down(self, touch):
        # Opaque to touches: the weather pill sits underneath this bar.
        if self.collide_point(*touch.pos):
            super().on_touch_down(touch)
            return True
        return super().on_touch_down(touch)

    def focus_done(self, focused):
        self.ids.done.focused = focused

    def _sync(self, *_):
        for tab in self._tabs:
            tab.edit_mode = self.edit_mode
            tab.live_mode = self.live_mode
            tab.accent_color = self.accent_color
        self.ids.done.accent_color = self.accent_color
