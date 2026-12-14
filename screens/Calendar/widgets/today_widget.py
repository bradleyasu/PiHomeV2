"""Home widget: the rest of today's events on a timeline.

Declared in ``screens/Calendar/manifest.json`` as ``calendar.today``. Same events
cache and service listener as the "Next event" chip (``next_event``); only the
payload differs. Long-press peeks the list of today's events.
"""

from screens.Calendar.widgets.next_event import NextEventWidget


class TodayWidget(NextEventWidget):
    today = True
