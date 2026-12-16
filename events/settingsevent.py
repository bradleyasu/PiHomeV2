import json

from events.pihomeevent import PihomeEvent
from interface.pihomescreenmanager import PIHOME_SCREEN_MANAGER
from util.configuration import CONFIG
from util.phlog import PIHOME_LOGGER


def _is_bool(section, key):
    try:
        from components.ActionPicker import settingsactions
        return any(r["section"] == section and r["key"] == key and r.get("type") == "bool"
                   for r in settingsactions.load())
    except Exception:
        return False


def _apply():
    """Apply the change as leaving Settings does: services (the wallpaper) restart
    and every screen re-reads its settings. On the main thread, without waiting."""
    def run():
        from util.helpers import get_app
        app = get_app()
        if app is not None and hasattr(app, "reload_configuration"):
            app.reload_configuration()
        else:
            PIHOME_SCREEN_MANAGER.reload_all()
    try:
        from util.helpers import run_on_main_thread_async
        run_on_main_thread_async(run)
    except Exception as e:
        PIHOME_LOGGER.error(f"SettingsEvent: could not apply: {e}")


class SettingsEvent(PihomeEvent):
    type = "settings"

    def __init__(self, section, key, value, **kwargs):
        super().__init__()
        self.section = section
        self.key = key
        self.value = value

    def execute(self):
        if not self.section or not self.key:
            return {
                "code": 400,
                "body": {"status": "error", "message": "section and key are required"},
            }
        if self.value is None:
            return {
                "code": 400,
                "body": {"status": "error", "message": "value is required"},
            }

        if isinstance(self.value, bool):
            stored = "1" if self.value else "0"
        else:
            stored = str(self.value)
            if stored.strip().lower() in ("true", "on", "yes") and _is_bool(self.section, self.key):
                stored = "1"
            elif stored.strip().lower() in ("false", "off", "no") and _is_bool(self.section, self.key):
                stored = "0"

        if CONFIG.c.has_option(self.section, self.key) and \
                CONFIG.c.get(self.section, self.key, raw=True) == stored:
            return {
                "code": 200,
                "body": {"status": "success", "message": "[{}].{} is already {}".format(
                    self.section, self.key, stored), "changed": False},
            }
        PIHOME_LOGGER.info(
            "SettingsEvent: setting [{}].{} = {}".format(self.section, self.key, stored)
        )
        CONFIG.set(self.section, self.key, stored)
        _apply()

        return {
            "code": 200,
            "body": {
                "status": "success",
                "message": "[{}].{} set to {}".format(self.section, self.key, stored),
            },
        }

    def to_json(self):
        return json.dumps({
            "type": self.type,
            "section": self.section,
            "key": self.key,
            "value": self.value,
        })

    def to_definition(self):
        return {
            "type": self.type,
            "section": self.type_def("string", True, "INI section name (e.g. 'bambulab', 'theme')"),
            "key": self.type_def("string", True, "INI key within the section (e.g. 'enabled', 'dark_mode')"),
            "value": self.type_def("string", True, "New value to write. Booleans (true/on/yes) become '1'/'0'; numbers are stringified. base.ini stores all values as strings. Applied like leaving Settings: services restart, screens reload."),
        }
