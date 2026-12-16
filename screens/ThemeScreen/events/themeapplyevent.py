"""``theme_apply`` - use a theme by name (the Themes screen's Undo, automations)."""

from events.pihomeevent import PihomeEvent


class ThemeApplyEvent(PihomeEvent):
    type = "theme_apply"

    def __init__(self, name=None, **kwargs):
        super().__init__()
        self.name = (name or "").strip()

    def execute(self):
        from screens.ThemeScreen import themeview
        from util.configuration import CONFIG
        from util.const import THEME_FILE
        from util.helpers import get_app, run_on_main_thread_async
        try:
            themeview.apply_theme(self.name, THEME_FILE)
        except FileNotFoundError:
            return {"code": 404, "body": {"status": "error",
                                          "message": "No theme named '%s'" % self.name}}
        CONFIG.set("theme", "active_theme", self.name)
        run_on_main_thread_async(lambda: get_app().reload_configuration())
        return {"code": 200, "body": {"status": "success",
                                      "message": "%s is on" % themeview.display_name(self.name)}}

    def to_definition(self):
        from screens.ThemeScreen import themeview
        names = {t["name"]: t["label"] for t in themeview.load_themes(True)}
        return {"type": self.type,
                "name": self.type_def("option", True, "The theme to use", options=names,
                                      label="Theme")}
