"""Home screen widget layout events: list widgets, read and change the layout.

These are the API behind the Home edit mode and picker (and a future web editor).
Every change goes through ``services/homelayout`` (``HOME_LAYOUT``), which saves
``cache/home_layout.json`` and tells the Home strip to redraw. Entry points run
events on the main thread (``execute_safe``), so they may notify UI directly.

Examples::

    {"type": "home_widgets_list"}
    {"type": "home_layout_get"}
    {"type": "home_widget_add", "id": "transit.next", "mode": "morning", "index": 0}
    {"type": "home_widget_add", "id": "pihole.blocked", "replace": "bambu.print"}
    {"type": "home_widget_remove", "id": "bambu.print"}
    {"type": "home_widget_move", "id": "emporia.power", "index": 0}
    {"type": "home_layout_mode", "mode": "night"}
    {"type": "home_layout_mode", "schedule": {"morning": "06:30-09:00", "evening": "18:00-22:00", "night": "22:00-06:00"}}
"""

from events.pihomeevent import PihomeEvent

_MODES = {"default": "Default", "morning": "Morning", "evening": "Evening", "night": "Night"}


def _layout():
    from services.homelayout.homelayout import HOME_LAYOUT
    return HOME_LAYOUT


def _ok(message, **body):
    return {"code": 200, "body": {"status": "success", "message": message,
                                  "layout": _layout().snapshot(), **body}}


def _run(message, fn):
    from services.homelayout.homelayout import LayoutError
    try:
        result = fn()
    except LayoutError as e:
        return {"code": e.code, "body": {"status": "error", "message": e.message}}
    return _ok(message(result) if callable(message) else message)


def _missing(name):
    return {"code": 400, "body": {"status": "error", "message": f"'{name}' is required"}}


class HomeWidgetsListEvent(PihomeEvent):
    """Every registered home widget, with its status and where it is placed."""

    type = "home_widgets_list"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        from util.homewidgets import HOME_WIDGETS
        layout = _layout().snapshot()
        widgets = []
        for entry in HOME_WIDGETS.list():
            d = entry.to_dict()
            d["status"] = HOME_WIDGETS.status_of(entry.id)
            d["placed"] = [m for m, ids in layout["layouts"].items() if entry.id in ids]
            widgets.append(d)
        return {"code": 200, "body": {"status": "success",
                                      "message": f"{len(widgets)} home widget(s)",
                                      "count": len(widgets), "widgets": widgets,
                                      "layout": layout}}

    def to_definition(self):
        return {"type": self.type}


class HomeLayoutGetEvent(PihomeEvent):
    """The home layout: chips per mode, the mode on screen, schedule, slots."""

    type = "home_layout_get"

    def __init__(self, mode=None, **kwargs):
        super().__init__()
        self.mode = mode

    def execute(self):
        snap = _layout().snapshot()
        if self.mode:
            if self.mode not in snap["layouts"]:
                return {"code": 400, "body": {"status": "error",
                                              "message": f"mode must be one of: {', '.join(_MODES)}"}}
            return {"code": 200, "body": {"status": "success", "message": "ok",
                                          "mode": self.mode, "ids": snap["layouts"][self.mode],
                                          "layout": snap}}
        return {"code": 200, "body": {"status": "success", "message": "ok", "layout": snap}}

    def to_definition(self):
        return {"type": self.type,
                "mode": self.type_def("option", False, "One mode only (omit for all)", _MODES)}


class HomeWidgetAddEvent(PihomeEvent):
    """Place a widget on a layout (default: the mode on screen)."""

    type = "home_widget_add"

    def __init__(self, id=None, mode=None, index=None, replace=None, **kwargs):
        super().__init__()
        self.id, self.mode, self.index, self.replace = id, mode, index, replace

    def execute(self):
        if not self.id:
            return _missing("id")
        return _run(f"Added {self.id}", lambda: _layout().add(
            self.id, mode=self.mode, index=self.index, replace=self.replace))

    def to_definition(self):
        return {"type": self.type,
                "id": self.type_def("string", True, "Widget id, e.g. transit.next"),
                "mode": self.type_def("option", False, "Layout to change (default: current)", _MODES),
                "index": self.type_def("integer", False, "Position, 0 = leftmost (default: end)"),
                "replace": self.type_def("string", False, "Widget id to swap out when full")}


class HomeWidgetRemoveEvent(PihomeEvent):
    """Take a widget off a layout."""

    type = "home_widget_remove"

    def __init__(self, id=None, mode=None, **kwargs):
        super().__init__()
        self.id, self.mode = id, mode

    def execute(self):
        if not self.id:
            return _missing("id")
        return _run(f"Removed {self.id}", lambda: _layout().remove(self.id, mode=self.mode))

    def to_definition(self):
        return {"type": self.type,
                "id": self.type_def("string", True, "Widget id"),
                "mode": self.type_def("option", False, "Layout to change (default: current)", _MODES)}


class HomeWidgetMoveEvent(PihomeEvent):
    """Move a placed widget to another position."""

    type = "home_widget_move"

    def __init__(self, id=None, index=None, mode=None, **kwargs):
        super().__init__()
        self.id, self.index, self.mode = id, index, mode

    def execute(self):
        if not self.id:
            return _missing("id")
        if self.index is None:
            return _missing("index")
        try:
            index = int(self.index)
        except (TypeError, ValueError):
            return {"code": 400, "body": {"status": "error", "message": "'index' must be a number"}}
        return _run(f"Moved {self.id}", lambda: _layout().move(self.id, index, mode=self.mode))

    def to_definition(self):
        return {"type": self.type,
                "id": self.type_def("string", True, "Widget id"),
                "index": self.type_def("integer", True, "New position, 0 = leftmost"),
                "mode": self.type_def("option", False, "Layout to change (default: current)", _MODES)}


class HomeLayoutModeEvent(PihomeEvent):
    """Switch the layout on screen now, and/or set the morning/evening/night schedule.

    With a schedule, a manual switch lasts until the next schedule boundary.
    """

    type = "home_layout_mode"

    def __init__(self, mode=None, schedule=None, **kwargs):
        super().__init__()
        self.mode, self.schedule = mode, schedule

    def execute(self):
        if not self.mode and self.schedule is None:
            return _missing("mode' or 'schedule")
        layout = _layout()

        def fn():
            if self.schedule is not None:
                layout.set_schedule(self.schedule)
            if self.mode:
                layout.set_mode(self.mode)
        return _run(lambda _r: f"Showing {layout.current_mode()} layout", fn)

    def to_definition(self):
        return {"type": self.type,
                "mode": self.type_def("option", False, "Layout to show now", _MODES),
                "schedule": self.type_def("json", False,
                                          "Windows, e.g. {\"night\": \"22:00-06:00\"}; "
                                          "an empty value clears a window")}
