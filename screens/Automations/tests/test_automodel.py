"""Headless tests for the Automations model: venv/bin/python -m unittest screens.Automations.tests.test_automodel"""

import unittest

from screens.Automations import automodel as m

BAMBU_DEF = {
    "type": "bambulab_state_alert",
    "id": {"type": "string", "required": False},
    "state": {"type": "option", "required": True, "label": "The printer",
              "options": {"FINISH": "Finishes a print", "FAILED": "Fails a print"}},
    "event": {"type": "event", "required": True},
    "cooldown": {"type": "integer", "required": False},
}

POWER_DEF = {
    "type": "emporia_power_alert",
    "id": {"type": "string", "required": True},
    "device": {"type": "option", "required": True, "options": {"Whole Home": "Whole home"}},
    "direction": {"type": "option", "required": False,
                  "options": {"above": "Goes above", "below": "Goes below"}},
    "limit": {"type": "number", "required": True, "unit": "W", "label": "Limit"},
    "cooldown": {"type": "integer", "required": False},
    "event": {"type": "event", "required": True},
}

HA_DEF = {
    "type": "hareact",
    "entity_id": {"type": "string", "required": True},
    "state": {"type": "string", "required": False},
    "action": {"type": "event", "required": True},
}

BT_DEF = {
    "type": "bluetooth_bind",
    "command": {"type": "option", "required": True, "options": {"btn_a": "btn_a"}},
    "device": {"type": "option", "required": False,
               "options": {"": "Any device", "AA:BB": "Desk remote"}},
    "event": {"type": "event", "required": True},
    "description": {"type": "string", "required": False, "hidden": True},
}

TOAST = {"type": "toast", "message": "hi"}


class FormTest(unittest.TestCase):

    def test_fields_skip_type_id_and_hidden(self):
        names = [f["name"] for f in m.form_fields(BT_DEF)]
        self.assertEqual(names, ["command", "device", "event"])
        self.assertNotIn("id", [f["name"] for f in m.form_fields(POWER_DEF)])

    def test_kinds(self):
        kinds = {f["name"]: f["kind"] for f in m.form_fields(POWER_DEF)}
        self.assertEqual(kinds, {"device": m.FIELD_OPTION, "direction": m.FIELD_OPTION,
                                 "limit": m.FIELD_NUMBER, "cooldown": m.FIELD_WAIT,
                                 "event": m.FIELD_EVENT})
        self.assertEqual(m.event_field(m.form_fields(HA_DEF)), "action")
        self.assertTrue(m.has_wait(m.form_fields(BAMBU_DEF)))
        self.assertFalse(m.has_wait(m.form_fields(HA_DEF)))

    def test_labels_and_options(self):
        state = m.form_fields(BAMBU_DEF)[0]
        self.assertEqual(state["label"], "The printer")
        self.assertEqual(state["options"][0], ("FINISH", "Finishes a print"))
        entity = m.form_fields(HA_DEF)[0]
        self.assertEqual(entity["label"], "Entity id")
        airplay = m.form_fields({"trigger": {"type": "option", "options": ["on_start"]}})[0]
        self.assertEqual(airplay["options"], [("on_start", "on_start")])

    def test_bool_is_yes_no(self):
        f = m.form_fields({"loud": {"type": "bool"}})[0]
        self.assertEqual(f["kind"], m.FIELD_OPTION)
        payload = m.build_payload("x", {}, [f], {"loud": "false"}, None)
        self.assertIs(payload["loud"], False)

    def test_initial_values(self):
        fields = m.form_fields(BT_DEF)
        self.assertEqual(m.initial_values(fields), {"command": "btn_a", "device": ""})
        self.assertEqual(m.initial_values(fields, {"command": "btn_a", "device": "AA:BB"}),
                         {"command": "btn_a", "device": "AA:BB"})
        one = m.form_fields({"s": {"type": "option", "required": True, "options": ["only"]}})
        self.assertEqual(m.initial_values(one), {"s": "only"})

    def test_missing(self):
        fields = m.form_fields(POWER_DEF)
        self.assertEqual(m.missing(fields, {"device": "Whole Home"}), ["Limit"])
        self.assertEqual(m.missing(fields, {"device": "Whole Home", "limit": 3000}), [])

    def test_value_label(self):
        fields = {f["name"]: f for f in m.form_fields(POWER_DEF)}
        self.assertEqual(m.value_label(fields["limit"], 3000.0), "3000 W")
        self.assertEqual(m.value_label(fields["direction"], "below"), "Goes below")
        self.assertEqual(m.value_label(fields["device"], ""), "")

    def test_parse_number(self):
        self.assertEqual(m.parse_number("3000"), 3000)
        self.assertEqual(m.parse_number("2.5"), 2.5)
        self.assertIsNone(m.parse_number("abc"))
        self.assertIsNone(m.parse_number(""))


class PayloadTest(unittest.TestCase):

    def test_power_gets_id_numbers_and_wait(self):
        fields = m.form_fields(POWER_DEF)
        p = m.build_payload("emporia_power_alert", POWER_DEF, fields,
                            {"device": "Whole Home", "direction": "above", "limit": "3000"},
                            TOAST, wait=600)
        self.assertEqual(p["limit"], 3000)
        self.assertEqual(p["cooldown"], 600)
        self.assertEqual(p["event"], TOAST)
        self.assertTrue(p["id"])

    def test_edit_keeps_id(self):
        fields = m.form_fields(BAMBU_DEF)
        p = m.build_payload("bambulab_state_alert", BAMBU_DEF, fields, {"state": "FINISH"},
                            TOAST, wait=0, rule_id="abc")
        self.assertEqual(p["id"], "abc")

    def test_ha_uses_its_own_action_name_and_no_id(self):
        fields = m.form_fields(HA_DEF)
        p = m.build_payload("hareact", HA_DEF, fields, {"entity_id": "light.x"}, TOAST, wait=60)
        self.assertEqual(p, {"type": "hareact", "entity_id": "light.x", "action": TOAST})

    def test_empty_option_is_left_out(self):
        fields = m.form_fields(BT_DEF)
        p = m.build_payload("bluetooth_bind", BT_DEF, fields,
                            {"command": "btn_a", "device": ""}, TOAST)
        self.assertNotIn("device", p)

    def test_replaced_rule(self):
        self.assertIsNone(m.replaced_rule_to_remove("a", {"id": "a"}))
        self.assertEqual(m.replaced_rule_to_remove("a", {"listener_id": "b"}), "a")
        self.assertEqual(m.replaced_rule_to_remove("a", {"rule": {"id": "c"}}), "a")
        self.assertIsNone(m.replaced_rule_to_remove(None, {"id": "b"}))

    def test_wait_text(self):
        self.assertEqual(m.wait_text(5), "5 s")
        self.assertEqual(m.wait_text(300), "5 min")
        self.assertEqual(m.wait_text(3600), "1 hour")
        self.assertEqual(m.wait_text(7200), "2 hours")
        self.assertEqual(m.wait_text(90), "2 min")

    def test_wait_index(self):
        self.assertEqual(m.wait_index(0), 0)
        self.assertEqual(m.wait_index(300), 1)
        self.assertEqual(m.wait_index(600), 2)
        self.assertEqual(m.wait_index("junk"), 0)


class OverviewTest(unittest.TestCase):

    SRC = {"key": "bambulab", "label": "BambuLab", "icon": "print", "category": "devices",
           "screen_id": "_bambulab", "create_event": "bambulab_state_alert",
           "can_toggle": True}

    def test_source_info_from_owner_manifest(self):
        class Store:
            key = "bambulab"
            label = "BambuLab"
            owner = "screens.BambuLab.services.bambu_service"
            icon = None
            category = None
            create_event = "bambulab_state_alert"
        info = m.source_info(Store(), {"BambuLab": {"glyph": "print", "category": "devices",
                                                    "id": "_bambulab"}})
        self.assertEqual((info["icon"], info["category"], info["screen_id"]),
                         ("print", "devices", "_bambulab"))
        Store.icon, Store.category = "airplay", "media"
        info = m.source_info(Store(), {})
        self.assertEqual((info["icon"], info["category"]), ("airplay", "media"))

    def test_owner_dir(self):
        self.assertEqual(m.owner_dir("screens.Bus.services.x"), "Bus")
        self.assertIsNone(m.owner_dir("util.rulestore"))
        self.assertIsNone(m.owner_dir(None))

    def test_card_meta(self):
        now = 10000
        c = m.card(self.SRC, {"id": "1", "last_fired": now - 240, "cooldown": 600},
                   "Printer goes COMPLETE", "Play the success sound", now)
        self.assertEqual(c["meta"], "Ran 4 min ago - waits 10 min")
        self.assertEqual(c["when"], "Printer goes COMPLETE")
        self.assertEqual(m.when_text("The printer fails"), "the printer fails")
        self.assertEqual(m.when_text("Whole Home goes above"), "Whole Home goes above")
        self.assertTrue(c["fresh"])
        c = m.card(self.SRC, {"id": "1", "enabled": False}, "x", "y", now)
        self.assertEqual(c["meta"], "Paused")
        c = m.card(self.SRC, {"id": "1"}, "x", "y", now)
        self.assertEqual(c["meta"], "Never ran")

    def test_pill_and_chips(self):
        cards = [m.card(self.SRC, {"id": "1"}, "a", "b"),
                 m.card(self.SRC, {"id": "2", "enabled": False}, "a", "b")]
        self.assertEqual(m.header_pill(cards), "1 on, 1 paused")
        self.assertEqual(m.header_pill([]), "None yet")
        self.assertEqual(m.chips([self.SRC], cards), [(None, "All", 2), ("bambulab", "BambuLab", 2)])
        self.assertEqual(len(m.filter_cards(cards, "other")), 0)

    def test_ideas_skip_existing(self):
        example = {"state": "FINISH", "event": {"type": "sfx", "name": "success"}}
        describe = lambda r: "Printer goes " + r["state"]
        out = m.ideas([(self.SRC, [example], [], describe)])
        self.assertEqual(out[0]["then"], "Play the success sound")
        self.assertEqual(out[0]["payload"]["type"], "bambulab_state_alert")
        existing = dict(example, id="x", cooldown=0, enabled=True)
        self.assertEqual(m.ideas([(self.SRC, [example], [existing], describe)]), [])



class WindowFormTest(unittest.TestCase):
    DEF = {"type": "x_alert", "state": {"type": "option", "required": True,
                                        "options": {"A": "A"}},
           "cooldown": {"type": "integer"}, "event": {"type": "event", "required": True}}

    def test_added_before_wait_and_event_when_the_store_allows(self):
        fields = m.form_fields(self.DEF)
        names = [f["name"] for f in m.with_window(fields, {"can_window": True})]
        self.assertEqual(names, ["state", "days", "hours", "start", "end", "cooldown", "event"])
        self.assertEqual(m.with_window(fields, {"can_window": False}), fields)

    def test_not_twice_when_the_event_declares_them(self):
        from util import rulewindow
        fields = m.form_fields(dict(self.DEF, **rulewindow.definition()))
        names = [f["name"] for f in m.with_window(fields, {"can_window": True})]
        self.assertEqual(names.count("days"), 1)

    def test_defaults_and_times_asked_only_between(self):
        fields = m.with_window(m.form_fields(self.DEF), {"can_window": True})
        values = m.initial_values(fields)
        self.assertEqual((values["days"], values["hours"]), ("", ""))
        self.assertNotIn("start", [f["name"] for f in m.visible_fields(fields, values)])
        values.update(state="A", hours="between")
        self.assertEqual(m.missing(fields, values), ["From", "Until"])
        rule = {"state": "A", "days": "weekdays", "hours": "between", "start": "07:00", "end": "09:00"}
        self.assertEqual(m.initial_values(fields, rule)["start"], "07:00")

    def test_window_values(self):
        self.assertEqual(m.window_values({"days": "weekends", "hours": "", "start": "7am"}),
                         {"days": "weekends", "hours": "", "start": "", "end": ""})
        self.assertEqual(m.window_values({"hours": "between", "start": "7am", "end": "9am"})["end"], "9am")


class ShowIfTest(unittest.TestCase):
    DEF = {
        "at": {"type": "option", "required": True, "options": {"time": "A set time", "sunset": "Sunset"},
               "default": "time"},
        "time": {"type": "string", "required": True, "show_if": {"at": ["time"]}},
        "offset": {"type": "option", "required": False, "options": {"0": "Right at it", "-15": "15 min before"},
                   "default": "0", "show_if": {"at": "sunset"}},
        "days": {"type": "option", "required": True, "options": {"daily": "Every day"}, "default": "daily"},
        "event": {"type": "event", "required": True},
    }

    def test_defaults_and_hidden_fields(self):
        fields = m.form_fields(self.DEF)
        values = m.initial_values(fields)
        self.assertEqual(values, {"at": "time", "offset": "0", "days": "daily"})
        self.assertEqual([f["name"] for f in m.visible_fields(fields, values)], ["at", "time", "days"])
        self.assertEqual(m.missing(fields, values), ["Time"])
        values["at"] = "sunset"
        self.assertEqual([f["name"] for f in m.visible_fields(fields, values)], ["at", "offset", "days"])
        self.assertEqual(m.missing(fields, values), [])

    def test_payload_drops_hidden_values(self):
        fields = m.form_fields(self.DEF)
        values = {"at": "sunset", "time": "22:00", "offset": "-15", "days": "daily"}
        p = m.build_payload("schedule_alert", self.DEF, fields, values, {"type": "sfx"})
        self.assertNotIn("time", p)
        self.assertEqual(p["offset"], "-15")

    def test_editing_keeps_the_rules_values(self):
        fields = m.form_fields(self.DEF)
        values = m.initial_values(fields, {"at": "sunset", "days": "daily"})
        self.assertNotIn("offset", values)   # no default poured into an existing rule


if __name__ == "__main__":
    unittest.main()
