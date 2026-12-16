"""Vestaboard events: put words or tiles on the board from anywhere in PiHome.

- ``vestaboard_message``: ``text`` (``|`` starts a line, ``{red}`` etc. is a
  colour tile), optional ``align`` (center/left), ``border`` (none/edge/rainbow),
  ``color`` (the edge colour), ``minutes`` (put back what was there after this
  long).
- ``vestaboard_quick``: show a saved quick message by ``name`` or ``id``.
- ``vestaboard_tiles``: ``rows``, an exact grid of character codes.
- ``vestaboard_clear`` and ``vestaboard_restore`` (put back what a timed
  message replaced).
- ``vestaboard_status``: what's on the board, as text and tiles.

Sends are queued (the board needs a few seconds between messages), so these
answer at once with what will be shown.

    {"type": "vestaboard_message", "text": "{green} Print done {green}|$job", "minutes": 15}
"""

from events.pihomeevent import PihomeEvent


def _svc():
    from screens.Vestaboard.services.vb_service import VESTABOARD
    return VESTABOARD


def _m():
    from screens.Vestaboard import vbmodel
    return vbmodel


def _bad(message, code=400):
    return {"code": code, "body": {"status": "error", "message": message}}


def _not_ready():
    svc = _svc()
    if svc.configured():
        return None
    return _bad(svc.setup_hint() or "The Vestaboard isn't set up", 503)


def _seconds(minutes):
    try:
        return _m().parse_minutes(minutes), None
    except (TypeError, ValueError):
        return None, _bad("'minutes' must be a number of minutes, up to 1440")


def _ok(message, info=None):
    body = {"status": "success", "message": message}
    svc = _svc()
    if info is not None:
        body["fits"] = info["fits"]
        if not info["fits"]:
            body["warning"] = "Too long for the board: the end was cut"
    body["size"] = [svc.rows, svc.cols]
    return {"code": 200, "body": body}


class VestaboardMessageEvent(PihomeEvent):
    type = "vestaboard_message"

    def __init__(self, text=None, align="center", border="none", color=None, minutes=None, **kwargs):
        super().__init__()
        self.text = text
        self.align = align
        self.border = border
        self.color = color
        self.minutes = minutes

    def execute(self):
        bad = _not_ready()
        if bad:
            return bad
        seconds, err = _seconds(self.minutes)
        if err:
            return err
        spec = {"text": self.text, "align": self.align, "border": self.border, "color": self.color}
        info = _svc().show(spec, "automation", seconds)
        if info is None:
            return _bad("'text' is required")
        grid, _ = _svc().layout(self.text, self.align, self.border, self.color)
        out = _ok("Showing it on the Vestaboard", info)
        out["body"]["lines"] = _m().lines(grid)
        return out

    def to_definition(self):
        m = _m()
        return {
            "type": self.type,
            "text": self.type_def("string", True, "The words. | starts a new line, {red} is a red tile",
                                  label="Message"),
            "align": self.type_def("option", False, "Where the words sit",
                                   {"center": "Centre", "left": "Left"}, label="Align"),
            "border": self.type_def("option", False, "Colour tiles down both sides",
                                    {"none": "None", "edge": "One colour", "rainbow": "Rainbow"},
                                    label="Border"),
            "color": self.type_def("option", False, "The border colour",
                                   {k: k.title() for k in m.COLOR_CODES}, label="Colour"),
            "minutes": self.type_def("number", False,
                                     "Put back what was there after this long (blank: leave it)",
                                     label="Show for", unit="min"),
        }


class VestaboardQuickEvent(PihomeEvent):
    type = "vestaboard_quick"

    def __init__(self, name=None, id=None, minutes=None, **kwargs):
        super().__init__()
        self.key = id or name
        self.minutes = minutes

    def execute(self):
        bad = _not_ready()
        if bad:
            return bad
        seconds, err = _seconds(self.minutes)
        if err:
            return err
        info = _svc().show_quick(self.key, "automation", seconds)
        if info is None:
            return _bad("No quick message called '%s'" % (self.key or ""), 404)
        return _ok("Showing the quick message", info)

    def to_definition(self):
        try:
            options = {q["id"]: q["name"] for q in _svc().quick}
        except Exception:
            options = {}
        return {"type": self.type,
                "id": self.type_def("option", True, "The quick message", options, label="Message"),
                "minutes": self.type_def("number", False, "Put back what was there after this long",
                                         label="Show for", unit="min")}


class VestaboardTilesEvent(PihomeEvent):
    type = "vestaboard_tiles"

    def __init__(self, rows=None, minutes=None, **kwargs):
        super().__init__()
        self.rows = rows
        self.minutes = minutes

    def execute(self):
        bad = _not_ready()
        if bad:
            return bad
        seconds, err = _seconds(self.minutes)
        if err:
            return err
        grid = _m().clean_grid(self.rows)
        if grid is None:
            return _bad("'rows' must be a list of rows of character codes")
        _svc().send(grid, "automation", seconds)
        return _ok("Putting the tiles on the Vestaboard")

    def to_definition(self):
        return {"type": self.type,
                "rows": self.type_def("string", True, "Rows of character codes, like [[0, 8, 9], ...]"),
                "minutes": self.type_def("number", False, "Put back what was there after this long",
                                         unit="min")}


class VestaboardClearEvent(PihomeEvent):
    type = "vestaboard_clear"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        bad = _not_ready()
        if bad:
            return bad
        _svc().clear("automation")
        return _ok("Clearing the Vestaboard")

    def to_definition(self):
        return {"type": self.type}


class VestaboardRestoreEvent(PihomeEvent):
    type = "vestaboard_restore"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        bad = _not_ready()
        if bad:
            return bad
        if not _svc().restore():
            return _bad("Nothing to put back", 404)
        return _ok("Putting back what was on the Vestaboard")

    def to_definition(self):
        return {"type": self.type}


class VestaboardStatusEvent(PihomeEvent):
    type = "vestaboard_status"

    def __init__(self, **kwargs):
        super().__init__()

    def execute(self):
        m = _m()
        svc = _svc()
        grid = svc.grid
        return {"code": 200, "body": {
            "status": "success", "configured": svc.configured(), "ready": svc.ready(),
            "error": svc.error, "size": [svc.rows, svc.cols], "lines": m.lines(grid),
            "rows": grid, "source": svc.source, "at": svc.at, "sending": svc.busy(),
            "restore_in": round(svc.restore_in()),
            "quick": [{"id": q["id"], "name": q["name"]} for q in svc.quick]}}

    def to_definition(self):
        return {"type": self.type}
