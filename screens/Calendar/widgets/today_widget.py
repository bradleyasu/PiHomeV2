"""Home widget: the rest of today's events on a timeline, in calendar colours.

Declared as ``calendar.today``. Same cache and listener as the "Next event" chip
(``next_event``); only the payload differs. Long-press peeks today's events.
"""

from screens.Calendar.widgets.next_event import NextEventWidget


class TodayWidget(NextEventWidget):
    kind = "today"
