"""Headless tests for the weather pill/panel rules: venv/bin/python -m unittest composites.WeatherPill.test_forecast"""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
os.environ.setdefault("TZ", "America/New_York")
import time  # noqa: E402
time.tzset()

from composites.WeatherPill import forecast as fc  # noqa: E402

NOW = datetime(2026, 12, 11, 17, 0, tzinfo=timezone.utc)   # 12:00 PM local (EST)


def hours(codes, start=NOW, temps=None, pops=None):
    out = []
    for i, code in enumerate(codes):
        out.append({"time": start + timedelta(hours=i), "code": code,
                    "temp": (temps[i] if temps else 34 + (i % 6)),
                    "pop": (pops[i] if pops else 0)})
    return out


def snap(**kw):
    base = {"configured": True, "available": True, "updated_at": NOW.timestamp() - 300,
            "temp": 34.4, "code": 1001, "is_day": True, "hours": hours([1001] * 30),
            "days": [], "alerts": [], "humidity": 82, "wind": 12.2, "wind_dir": 315,
            "uv": 1, "pop": 10, "sunset": NOW.replace(hour=21, minute=58)}
    base.update(kw)
    return base


class PillStates(unittest.TestCase):
    def test_nothing_changing_shows_high_low(self):
        p = fc.pill(snap(hours=hours([1001] * 30, temps=[30 + (i % 12) for i in range(30)])), NOW)
        self.assertEqual(p["tone"], fc.TONE_DEFAULT)
        self.assertEqual(p["temp"], "34°")
        self.assertEqual(p["note"], "H 41°  L 30°")

    def test_change_coming_names_the_first_wet_hour(self):
        codes = [1001] * 4 + [5000] * 6 + [1001] * 20
        pops = [0] * 4 + [70] * 6 + [0] * 20
        p = fc.pill(snap(hours=hours(codes, pops=pops)), NOW)
        self.assertEqual(p["tone"], fc.TONE_CHANGE)
        self.assertEqual(p["note"], "Snow at 4 PM")

    def test_low_probability_precip_is_ignored(self):
        codes = [1001] * 4 + [4200] * 2 + [1001] * 24
        p = fc.pill(snap(hours=hours(codes, pops=[10] * 30)), NOW)
        self.assertEqual(p["tone"], fc.TONE_DEFAULT)

    def test_change_beyond_six_hours_is_not_mentioned(self):
        codes = [1001] * 8 + [5000] * 4 + [1001] * 18
        p = fc.pill(snap(hours=hours(codes, pops=[80] * 30)), NOW)
        self.assertEqual(p["tone"], fc.TONE_DEFAULT)

    def test_happening_now_says_when_it_ends(self):
        codes = [5100] * 9 + [1001] * 20
        p = fc.pill(snap(code=5100, hours=hours(codes)), NOW)
        self.assertEqual(p["tone"], fc.TONE_NOW)
        self.assertEqual(p["note"], "Snowing · ends 9 PM")
        self.assertEqual(p["glyph"], fc.GLYPH_SNOW)

    def test_happening_now_without_an_end(self):
        p = fc.pill(snap(code=4001, hours=hours([4001] * 30)), NOW)
        self.assertEqual(p["note"], "Raining")

    def test_alert_wins_over_weather(self):
        alert = {"title": "Winter Storm Warning", "severity": "severe",
                 "start": NOW - timedelta(hours=1), "end": NOW + timedelta(hours=10)}
        p = fc.pill(snap(code=5100, alerts=[alert]), NOW)
        self.assertEqual(p["tone"], fc.TONE_ALERT)
        self.assertEqual(p["note"], "Winter Storm Warning")

    def test_minor_expired_and_distant_alerts_are_ignored(self):
        alerts = [
            {"title": "Minor", "severity": "minor", "start": None, "end": None},
            {"title": "Old", "severity": "severe", "start": None, "end": NOW - timedelta(minutes=1)},
            {"title": "Later", "severity": "extreme", "start": NOW + timedelta(hours=5), "end": None},
        ]
        self.assertEqual(fc.pill(snap(alerts=alerts), NOW)["tone"], fc.TONE_DEFAULT)

    def test_most_severe_alert_first(self):
        alerts = [{"title": "Advisory", "severity": "moderate", "start": None, "end": None},
                  {"title": "Warning", "severity": "extreme", "start": None, "end": None}]
        self.assertEqual(fc.pill(snap(alerts=alerts), NOW)["note"], "Warning")

    def test_stale_data(self):
        p = fc.pill(snap(updated_at=NOW.timestamp() - 2 * 3600 - 60), NOW)
        self.assertEqual(p["tone"], fc.TONE_STALE)
        self.assertEqual(p["note"], "Updated 2 h ago")
        self.assertEqual(p["temp"], "34°")

    def test_not_set_up(self):
        p = fc.pill(snap(configured=False), NOW)
        self.assertEqual((p["temp"], p["note"], p["tone"]), ("--°", "Add API key in Settings", fc.TONE_SETUP))

    def test_waiting_for_first_data(self):
        p = fc.pill(snap(available=False, updated_at=None), NOW)
        self.assertEqual(p["temp"], "--°")
        self.assertEqual(p["tone"], fc.TONE_STALE)


class Helpers(unittest.TestCase):
    def test_family_and_glyph(self):
        self.assertEqual(fc.family(4200), "rain")
        self.assertEqual(fc.family(5101), "snow")
        self.assertEqual(fc.family(6001), "ice")
        self.assertEqual(fc.family(8000), "storm")
        self.assertIsNone(fc.family(1001))
        self.assertIsNone(fc.family(None))
        self.assertEqual(fc.glyph(1000, is_day=False), fc.GLYPH_MOON)
        self.assertEqual(fc.glyph(2100), fc.GLYPH_FOG)

    def test_labels(self):
        self.assertEqual(fc.hour_label(NOW), "12 PM")
        self.assertEqual(fc.hour_label(NOW + timedelta(hours=13), short=True), "1a")
        self.assertEqual(fc.compass(315), "NW")
        self.assertEqual(fc.compass(359), "N")
        self.assertEqual(fc.clock_label(NOW.replace(hour=21, minute=58)), "4:58")

    def test_hourly_steps_and_clamps(self):
        rows = fc.hourly(snap(hours=hours([1001] * 30, pops=[120] + [5] * 29)), NOW, count=8, step=2)
        self.assertEqual(len(rows), 8)
        self.assertEqual([r["label"] for r in rows[:3]], ["12p", "2p", "4p"])
        self.assertEqual(rows[0]["pop"], 100)

    def test_daily_skips_today_and_partial_days(self):
        start = datetime(2026, 12, 11, 5, 0, tzinfo=timezone.utc)   # midnight local
        hrs = hours([1001] * (24 * 4 + 6), start=start,
                    temps=[20 + (i % 24) for i in range(24 * 4 + 6)])
        days = [{"time": start + timedelta(days=1), "code": 5000}]
        rows = fc.daily(snap(hours=hrs, days=days), NOW)
        self.assertEqual([r["name"] for r in rows], ["Sat", "Sun", "Mon"])
        self.assertEqual((rows[0]["lo"], rows[0]["hi"]), (20, 43))
        self.assertEqual(rows[0]["cond"], "Snow")

    def test_stats(self):
        self.assertEqual(fc.stats(snap()), [("WIND", "12 NW"), ("HUMID", "82%"), ("UV", "1 Low"),
                                            ("PRECIP", "10%"), ("SUNSET", "4:58")])

    def test_snapshot_from_service_object(self):
        class Svc:
            enabled, api_key, data_avail, updated_at = 1, "k", True, NOW.timestamp()
            temperature, feels_like, weather_code = 31.2, 25, 5100
            humidity, wind_speed, wind_direction, uv_index, precip_propability = 80, 9, 90, 0, 60
            sunset_time = "2026-12-11T21:58:00Z"
            future = [{"startTime": "2026-12-11T17:00:00Z", "values": {"weatherCode": 5100, "temperature": 31, "precipitationProbability": 70}},
                      {"startTime": None, "values": {}}]
            future_daily = [{"startTime": "2026-12-12T11:00:00Z", "values": {"weatherCodeDay": 1000}}]
            insights = []
            def is_currently_day(self):
                return True
        s = fc.snapshot(Svc())
        self.assertTrue(s["configured"])
        self.assertEqual(len(s["hours"]), 1)
        self.assertEqual(s["days"][0]["code"], 1000)
        self.assertEqual(fc.pill(s, NOW)["note"], "Snowing")


if __name__ == "__main__":
    unittest.main()
