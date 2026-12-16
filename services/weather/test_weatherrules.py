"""venv/bin/python -m unittest services.weather.test_weatherrules"""
import unittest
from datetime import datetime, timedelta, timezone

from services.weather import weatherrules as wr

NOW = datetime(2026, 12, 16, 15, 10, tzinfo=timezone.utc)


def hour(offset_h, chance):
    t = (NOW.replace(minute=0) + timedelta(hours=offset_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"startTime": t, "values": {"precipitationProbability": chance}}


class WeatherRulesTest(unittest.TestCase):
    def test_rain_window(self):
        hourly = [hour(0, 10), hour(1, 20), hour(2, 70)]
        rule = {"when": "rain", "limit": 60, "hours": "1"}
        self.assertFalse(wr.evaluate(rule, {"hourly": hourly}, NOW)[0])
        rule["hours"] = "3"
        true, values = wr.evaluate(rule, {"hourly": hourly}, NOW)
        self.assertTrue(true)
        self.assertEqual(values["chance"], "70%")
        self.assertEqual(values["when"], "in 110 min")

    def test_limits(self):
        self.assertTrue(wr.evaluate({"when": "temp_below", "limit": 32}, {"temperature": 30.2}, NOW)[0])
        self.assertFalse(wr.evaluate({"when": "temp_below", "limit": 32}, {"temperature": 33}, NOW)[0])
        self.assertTrue(wr.evaluate({"when": "wind_above", "limit": 20}, {"wind_speed": 25}, NOW)[0])
        self.assertFalse(wr.evaluate({"when": "uv_above", "limit": 5}, {"uv_index": None}, NOW)[0])

    def test_fires_on_the_edge_only(self):
        store = wr.RULES
        fired = []
        orig = store.fire
        store.fire = lambda rule, values=None, force=False: fired.append(rule["id"]) or True
        try:
            store.list = lambda: {"body": {"rules": [{"id": "cold", "when": "temp_below", "limit": 32}]}}
            wr._latched.clear()
            wr.check({"temperature": 20}, NOW)       # startup: already cold, no fire
            wr.check({"temperature": 25}, NOW)
            self.assertEqual(fired, [])
            wr.check({"temperature": 40}, NOW)
            wr.check({"temperature": 30}, NOW)       # crossed down: fires
            wr.check({"temperature": 29}, NOW)
            self.assertEqual(fired, ["cold"])
        finally:
            store.fire = orig
            del store.list

    def test_describe_and_validate(self):
        r = {"when": "rain", "limit": None}
        self.assertIsNone(wr.validate(r))
        self.assertEqual((r["limit"], r["hours"]), (50, "1"))
        self.assertEqual(wr.describe(r), "It's likely to rain or snow within the hour (50%+)")
        self.assertEqual(wr.describe({"when": "temp_below", "limit": 32}), "The temperature drops below 32F")
        self.assertIsNotNone(wr.validate({"when": "temp_above"}))
        self.assertIsNotNone(wr.validate({"when": "hail", "limit": 1}))


if __name__ == "__main__":
    unittest.main()
