"""venv/bin/python -m unittest services.weather.test_weatherrules"""
import unittest
from datetime import datetime, timedelta, timezone

from services.weather import weatherrules as wr

NOW = datetime(2026, 12, 16, 15, 10, tzinfo=timezone.utc)


def hour(offset_h, chance, **values):
    t = (NOW.replace(minute=0) + timedelta(hours=offset_h)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"startTime": t, "values": dict(values, precipitationProbability=chance)}


class WeatherRulesTest(unittest.TestCase):
    def test_rain_window(self):
        hourly = [hour(0, 10), hour(1, 20), hour(2, 70)]
        rule = {"when": "rain", "chance": 60, "within": "1"}
        self.assertFalse(wr.evaluate(rule, {"hourly": hourly}, NOW)[0])
        rule["within"] = "3"
        true, values = wr.evaluate(rule, {"hourly": hourly}, NOW)
        self.assertTrue(true)
        self.assertEqual(values["chance"], "70%")
        self.assertEqual(values["when"], "in 2 hours")

    def test_rain_and_snow_apart(self):
        hourly = [hour(0, 70, precipitationType=2), hour(1, 80, precipitationType=1),
                  hour(3, 90, precipitationType=0, weatherCode=5100)]
        snow = {"when": "snow", "chance": 60, "within": "1"}
        rain = {"when": "rain", "chance": 60, "within": "1"}
        self.assertEqual(wr.evaluate(snow, {"hourly": hourly}, NOW), (True, {"chance": "70%", "when": "now"}))
        self.assertEqual(wr.evaluate(rain, {"hourly": hourly}, NOW)[1]["when"], "in 50 min")
        self.assertFalse(wr.evaluate(rain, {"hourly": hourly[:1]}, NOW)[0])

    def test_kind(self):
        self.assertEqual(wr.kind({"precipitationType": 3}), "rain")      # freezing rain
        self.assertEqual(wr.kind({"precipitationType": 4}), "snow")      # ice pellets
        self.assertEqual(wr.kind({"weatherCode": 51010}), "snow")        # 5-digit day code
        self.assertEqual(wr.kind({"weatherCode": 8000}), "rain")
        self.assertEqual(wr.kind({"snowAccumulation": 0.3, "rainAccumulation": 0.01}), "snow")
        self.assertEqual(wr.kind({"temperature": 28}), "snow")
        self.assertEqual(wr.kind({}), "rain")

    def test_snow_total(self):
        hourly = [hour(h, 80, snowAccumulation=0.5 if 4 <= h < 12 else 0) for h in range(0, 30)]
        rule = {"when": "snow_total", "amount": 3, "span": "24"}
        true, values = wr.evaluate(rule, {"hourly": hourly}, NOW)
        self.assertTrue(true)
        self.assertEqual(values, {"amount": "4 in", "when": "in 4 hours", "hours": "24"})
        self.assertFalse(wr.evaluate(dict(rule, span="6"), {"hourly": hourly}, NOW)[0])   # 1 in by then
        self.assertFalse(wr.evaluate(dict(rule, amount=5), {"hourly": hourly}, NOW)[0])
        self.assertFalse(wr.evaluate({"when": "rain_total", "amount": 0.1}, {"hourly": hourly}, NOW)[0])

    def test_total_holds_until_it_halves(self):
        def snow(inches):
            return {"hourly": [hour(2, 80, snowAccumulation=inches)]}
        rule = {"id": "big", "when": "snow_total", "amount": 3}
        self.assertFalse(wr.evaluate(rule, snow(2.0), NOW)[0])
        self.assertTrue(wr.evaluate(rule, snow(2.0), NOW, was=True)[0])
        self.assertFalse(wr.evaluate(rule, snow(1.4), NOW, was=True)[0])
        fired = []
        orig = wr.RULES.fire
        wr.RULES.fire = lambda rule, values=None, force=False: fired.append(values["amount"]) or True
        try:
            wr.RULES.list = lambda: {"body": {"rules": [rule]}}
            wr._latched.clear()
            for inches in (0, 3.2, 2.8, 3.1, 1, 3.5):
                wr.check(snow(inches), NOW)
            self.assertEqual(fired, ["3.2 in", "3.5 in"])
        finally:
            wr.RULES.fire = orig
            del wr.RULES.list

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
        r = {"when": "rain", "chance": None, "limit": 4, "span": "24"}
        self.assertIsNone(wr.validate(r))
        self.assertEqual(r, {"when": "rain", "chance": 50, "within": "1"})
        self.assertEqual(wr.describe(r), "It's likely to rain within the hour (50%+)")
        self.assertEqual(wr.describe({"when": "snow", "chance": 70, "within": "12"}),
                         "It's likely to snow within 12 hours (70%+)")
        t = {"when": "snow_total"}
        self.assertIsNone(wr.validate(t))
        self.assertEqual(t, {"when": "snow_total", "amount": 3, "span": "24"})
        self.assertEqual(wr.describe(t), "3 in or more of snow is forecast over the next 24 hours")
        self.assertIsNotNone(wr.validate({"when": "snow_total", "amount": 0}))
        self.assertIsNotNone(wr.validate({"when": "snow", "chance": 150}))
        self.assertIsNotNone(wr.validate({"when": "rain_total", "span": "5"}))
        self.assertEqual(wr.describe({"when": "temp_below", "limit": 32}), "The temperature drops below 32F")
        self.assertIsNotNone(wr.validate({"when": "temp_above"}))
        self.assertIsNotNone(wr.validate({"when": "hail", "limit": 1}))


if __name__ == "__main__":
    unittest.main()
