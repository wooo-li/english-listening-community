"""Installation namespaces must not collide with the legacy production IDs."""
import json
import unittest

from listening.mqtt_bridge import MQTTBridge, identity_settings
from test_mqtt import FakeEngine


class InstanceIdentityTests(unittest.TestCase):
    def test_existing_configuration_keeps_all_legacy_names(self):
        self.assertEqual(identity_settings({}), {
            "prefix": "english_listening", "client_id": "english-listening-service",
            "entity_prefix": "el_", "unique_id_prefix": "english_listening_",
            "device_id_prefix": "english_listening_",
        })
        definitions = MQTTBridge(FakeEngine(), {}, "http://library.test/").discovery()
        state = next(item for item in definitions.values() if item["default_entity_id"] == "sensor.el_plan_1_state")
        self.assertEqual(state["unique_id"], "english_listening_plan_1_sensor_state")
        self.assertEqual(state["device"]["identifiers"], ["english_listening_plan_1"])

    def test_two_installations_have_disjoint_discovery_and_device_ids(self):
        configs = [{"instance_id": value} for value in ("development", "staging")]
        first, second = [MQTTBridge(FakeEngine(), cfg, "http://library.test/").discovery() for cfg in configs]
        for extract in (
            lambda rows: set(rows),
            lambda rows: {row["unique_id"] for row in rows.values()},
            lambda rows: {row["default_entity_id"] for row in rows.values()},
            lambda rows: {identifier for row in rows.values() for identifier in row["device"]["identifiers"]},
        ):
            self.assertFalse(extract(first) & extract(second))
        self.assertNotEqual(identity_settings(configs[0])["client_id"], identity_settings(configs[1])["client_id"])
        self.assertNotEqual(identity_settings(configs[0])["prefix"], identity_settings(configs[1])["prefix"])

    def test_explicit_transport_names_are_preserved(self):
        value = identity_settings({"instance_id": "kitchen", "prefix": "/house/listening/", "client_id": "custom-client"})
        self.assertEqual(value["prefix"], "house/listening")
        self.assertEqual(value["client_id"], "custom-client")
        self.assertEqual(value["entity_prefix"], "el_kitchen_")

    def test_invalid_instance_and_wildcard_topics_are_rejected(self):
        for config in ({"instance_id": "MixedCase"}, {"instance_id": "a/b"}, {"instance_id": "a-b"},
                       {"instance_id": 7}, {"prefix": ""}, {"prefix": "a/#"},
                       {"prefix": "a/+"}, {"client_id": ""}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                identity_settings(config)


class InstanceCommandIdentityTests(unittest.IsolatedAsyncioTestCase):
    async def test_device_refresh_catalog_and_requests_remain_installation_scoped(self):
        first_engine, second_engine = FakeEngine(), FakeEngine()
        second_engine.ma.player_catalog[0]["name"] = "Other installation output"
        first = MQTTBridge(first_engine, {"instance_id": "development"}, "http://library.test/")
        second = MQTTBridge(second_engine, {"instance_id": "staging"}, "http://library.test/")
        body = json.dumps({"action": "refresh_players", "request_id": "same-client-request"}).encode()
        first_topic = first.prefix + "/plan_1/action"
        await first.handle_message(first_topic, body)
        await second.handle_message(first_topic, body)
        self.assertEqual(first_engine.ma.player_catalog_reads, 1)
        self.assertEqual(second_engine.ma.player_catalog_reads, 0)
        self.assertEqual(second.state_payload(second_engine.get_plan("plan_1"))["player_options"], [])
        await second.handle_message(second.prefix + "/plan_1/action", body)
        self.assertEqual(second_engine.ma.player_catalog_reads, 1)
        first_payload = first.state_payload(first_engine.get_plan("plan_1"))
        second_payload = second.state_payload(second_engine.get_plan("plan_1"))
        self.assertEqual(first_payload["player_options"][0]["name"], "First speaker")
        self.assertEqual(second_payload["player_options"][0]["name"], "Other installation output")
        self.assertTrue(first_payload["last_result"]["ok"])
        self.assertTrue(second_payload["last_result"]["ok"])
