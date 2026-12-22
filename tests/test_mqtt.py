import copy
import asyncio
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from listening.mqtt_bridge import DAYS, MQTTBridge, _parse_value, playlist_options
from listening.messages import describe_message


class FakeMA:
    def __init__(self):
        self.player_catalog_reads = 0
        self.player_catalog_error = None
        self.player_catalog = [
            {"player_id": "speaker-one", "name": "First speaker", "protocol": "Sendspin", "available": True, "enabled": True},
            {"player_id": "speaker-two", "name": "Second speaker", "protocol": "AirPlay", "available": True, "enabled": True},
        ]

    async def players(self):
        self.player_catalog_reads += 1
        if self.player_catalog_error:
            raise self.player_catalog_error
        return copy.deepcopy(self.player_catalog)


class FakeEngine:
    async def player_catalog(self):
        return await self.ma.players()

    def __init__(self):
        self.calls = []
        self.seek_attempts = []
        self.player_id = "speaker-one"
        self.players = {
            "speaker-one": {"player_id": "speaker-one", "available": True, "volume_level": 26, "muted": False},
            "speaker-two": {"player_id": "speaker-two", "available": True, "volume_level": 18, "muted": False},
        }
        self.player = self.players[self.player_id]
        self.player_reads = []
        self.volume_expectations = []
        self.ma = FakeMA()
        self.data = []
        for number in range(1, 4):
            config = {"name": f"Plan {number}", "enabled": False, "playlist_uri": "",
                      "player_id": self.player_id,
                      "track_repeats": 1, "group_rounds": 1, "resume": "position", "manual_time_mode": "separate",
                      "days": {day: {"enabled": True, "start": "18:00", "minutes": 30} for day in DAYS}}
            self.data.append({"id": f"plan_{number}", "config": copy.deepcopy(config),
                              "draft": copy.deepcopy(config), "dirty": False, "status": "Ready",
                              "error": "", "progress": {}, "next_run": None, "revision": 1,
                              "playback_state": "Ready", "actions": ["play"], "session": None,
                              "daily": {"date": "2026-11-09", "target_seconds": 1800,
                                        "played_seconds": 0, "remaining_seconds": 1800}})

    def states(self):
        states = copy.deepcopy(self.data)
        for state in states:
            state["player"] = copy.deepcopy(self.players[self.target_player(state)])
        return states

    def target_player(self, state):
        session = state.get("session")
        if session and session.get("status") in {"playing", "paused"} and session.get("remaining_seconds", 0) > 0:
            return session["config"]["player_id"]
        return state["config"]["player_id"]

    def get_plan(self, plan_id):
        return self.states()[int(plan_id[-1]) - 1]

    async def update_draft(self, plan_id, path, value):
        self.calls.append(("update", plan_id, path, value))
        state = self.data[int(plan_id[-1]) - 1]
        target = state["draft"]
        parts = path.split(".")
        for part in parts[:-1]:
            target = target[part]
        target[parts[-1]] = value
        state["dirty"] = state["draft"] != state["config"]

    async def save_plan(self, plan_id, reset_playlist=False, **kwargs):
        state = self.data[int(plan_id[-1]) - 1]
        if "expected_revision" in kwargs and kwargs["expected_revision"] != state["revision"]:
            raise ValueError("This plan changed. Reload it before saving.")
        self.calls.append(("save", plan_id, reset_playlist, copy.deepcopy(kwargs)) if kwargs else
                          ("save", plan_id, reset_playlist))
        state["config"] = copy.deepcopy(kwargs.get("config", state["draft"]))
        state["draft"] = copy.deepcopy(state["config"])
        state["dirty"] = False
        state["revision"] += 1
        return copy.deepcopy(state)

    async def command(self, plan_id, action):
        self.calls.append(("command", plan_id, action))

    async def set_volume(self, value, plan_id=None, expected_player_id=None):
        self.volume_expectations.append(expected_player_id)
        target = self.target_player(self.get_plan(plan_id)) if plan_id else self.player_id
        if expected_player_id is not None and expected_player_id != target:
            raise ValueError("The output device changed. Refresh before changing volume.")
        self.calls.append(("volume", plan_id, value))
        self.players[target]["volume_level"] = value
        return copy.deepcopy(self.players[target])

    async def skip_track(self, plan_id, track_token):
        self.calls.append(("skip_track", plan_id, track_token))

    async def seek(self, plan_id, position_seconds, track_token):
        self.seek_attempts.append((plan_id, position_seconds, track_token))
        if track_token == "stale-token":
            raise ValueError("The current track changed. Try again from its updated position.")
        self.calls.append(("seek", plan_id, position_seconds, track_token))
        state = self.data[int(plan_id[-1]) - 1]
        state["progress"]["position"] = position_seconds
        return copy.deepcopy(state)

    async def player_state(self, plan_id=None):
        target = self.target_player(self.get_plan(plan_id)) if plan_id else self.player_id
        self.player_reads.append((plan_id, target))
        return copy.deepcopy(self.players[target])

    async def discard_draft(self, plan_id, expected_revision=None):
        self.calls.append(("discard", plan_id, expected_revision))


class MQTTDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.engine = FakeEngine()
        self.bridge = MQTTBridge(self.engine, {}, "http://nas:8097/")

    def test_each_day_has_separate_switch_time_and_duration(self):
        definitions = self.bridge.discovery()
        for plan in ("plan_1", "plan_2", "plan_3"):
            for day in DAYS:
                for domain, field in (("switch", "enabled"), ("time", "start"), ("number", "minutes")):
                    entity_id = f"{domain}.el_{plan}_{day}_{field}"
                    found = [item for item in definitions.values() if item["default_entity_id"] == entity_id]
                    self.assertEqual(len(found), 1)
                    self.assertEqual(found[0]["command_topic"], f"english_listening/{plan}/set/days.{day}.{field}")

    def test_commands_are_never_retained_and_ids_are_unique(self):
        definitions = list(self.bridge.discovery().values())
        self.assertEqual(len({item["unique_id"] for item in definitions}), len(definitions))
        for item in definitions:
            if "command_topic" in item:
                self.assertIs(item["retain"], False)

    def test_duplicate_names_preserve_both_playlists_and_existing_suffixes(self):
        options = playlist_options([
            {"uri": "library://playlist/3", "name": "Stories (1)"},
            {"uri": "library://playlist/2", "name": "Stories"},
            {"uri": "library://playlist/1", "name": "Stories"},
            {"uri": "library://playlist/4", "name": "Choose a playlist"},
        ])
        self.assertEqual(len(options), 5)
        self.assertEqual(set(options.values()), {"", "library://playlist/1", "library://playlist/2", "library://playlist/3", "library://playlist/4"})
        self.assertEqual(options["Stories (1)"], "library://playlist/3")
        self.assertEqual(options, playlist_options(list(reversed([
            {"uri": "library://playlist/3", "name": "Stories (1)"},
            {"uri": "library://playlist/2", "name": "Stories"},
            {"uri": "library://playlist/1", "name": "Stories"},
            {"uri": "library://playlist/4", "name": "Choose a playlist"},
        ]))))

    def test_selected_missing_playlist_has_valid_select_state(self):
        self.engine.data[0]["config"]["playlist_uri"] = "library://playlist/missing"
        self.engine.data[0]["draft"]["playlist_uri"] = "library://playlist/missing"
        payload = self.bridge.state_payload(self.engine.states()[0])
        selected = next(item for item in self.bridge.discovery().values()
                        if item["default_entity_id"] == "select.el_plan_1_playlist")
        self.assertIn(payload["playlist_label"], selected["options"])
        self.assertNotIn("library://", payload["playlist_label"])

    def test_time_format_and_numeric_bounds(self):
        self.assertEqual(_parse_value("days.mon.start", "09:45:00", {}), "09:45")
        self.assertEqual(_parse_value("days.sun.minutes", "45.0", {}), 45)
        self.assertIs(_parse_value("days.tue.enabled", "OFF", {}), False)
        for path, value in (("days.mon.start", "25:00"), ("days.mon.start", "09:00:30"),
                            ("days.sun.minutes", "nan"), ("days.sun.minutes", "0"),
                            ("days.sun.minutes", "121"), ("group_rounds", "1.5")):
            with self.subTest(path=path, value=value), self.assertRaises(ValueError):
                _parse_value(path, value, {})

    def test_name_limit_matches_engine_validation(self):
        self.assertEqual(_parse_value("name", "x" * 64, {}), "x" * 64)
        with self.assertRaises(ValueError):
            _parse_value("name", "x" * 65, {})
        entity = next(item for item in self.bridge.discovery().values()
                      if item["default_entity_id"] == "text.el_plan_1_name")
        self.assertEqual(entity["max"], 64)

    def test_active_progress_uses_running_rules_after_next_session_settings_are_saved(self):
        state = self.engine.states()[0]
        state["config"].update(track_repeats=1, group_rounds=2)
        state["session_config"] = {**state["config"], "track_repeats": 3, "group_rounds": 4}
        state["progress"] = {"track_count": 5, "track_index": 1, "repeat_index": 2,
                             "round_index": 2, "position": 8}
        payload = self.bridge.state_payload(state)
        self.assertIn("Play 3/3", payload["progress_label"])
        self.assertIn("Round 3/4", payload["progress_label"])
        self.assertEqual(payload["save_label"], "Saved for the next session")
        state["dirty"] = True
        self.assertEqual(self.bridge.state_payload(state)["save_label"], "Unsaved changes")

    def test_dashboard_uses_plan_state_cards_without_exposed_reset_entities(self):
        path = Path(__file__).resolve().parents[1] / "home-assistant" / "listening-dashboard.yaml"
        dashboard = json.loads(path.read_text())
        known = {item["default_entity_id"] for item in self.bridge.discovery().values()}
        references = set()
        plan_cards = []

        def walk(value):
            if isinstance(value, dict):
                entity = value.get("entity")
                if isinstance(entity, str):
                    references.add(entity)
                    self.assertFalse(entity.endswith(("_reset", "_save_reset_playlist")))
                if value.get("type") == "custom:english-listening-plan-card":
                    plan_cards.append(value)
                    references.add(value.get("state_entity", "sensor.el_" + value["plan_id"] + "_state"))
                for child in value.values():
                    walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)

        walk(dashboard)
        self.assertTrue(references)
        self.assertLessEqual(references, known)
        self.assertEqual([card["plan_id"] for card in plan_cards], ["plan_1", "plan_2", "plan_3"])

    def test_enriched_state_sensor_and_live_volume_discovery(self):
        definitions = list(self.bridge.discovery().values())
        for plan in ("plan_1", "plan_2", "plan_3"):
            state = next(item for item in definitions if item["default_entity_id"] == f"sensor.el_{plan}_state")
            self.assertEqual(state["json_attributes_topic"], f"english_listening/{plan}/state")
            self.assertIn("playback_state", state["value_template"])
            volume = next(item for item in definitions if item["default_entity_id"] == f"number.el_{plan}_volume")
            self.assertIn("player.volume_level", volume["value_template"])
            self.assertEqual([volume["min"], volume["max"]], [0, 100])

    def test_enriched_payload_exposes_saved_state_and_playlist_options(self):
        self.bridge.set_catalog([{"uri": "library://playlist/8", "name": "Stories"}])
        self.bridge._players = {self.engine.player_id: copy.deepcopy(self.engine.player)}
        payload = self.bridge.state_payload(self.engine.states()[0])
        self.assertIn({"label": "Stories", "uri": "library://playlist/8"}, payload["playlist_options"])
        self.assertEqual(payload["player"]["volume_level"], 26)
        self.assertEqual(payload["actions"], ["play"])
        self.assertEqual(payload["revision"], 1)
        self.assertEqual(payload["config"]["manual_time_mode"], "separate")

    def test_state_payload_preserves_seek_capability_and_track_token(self):
        state = self.engine.states()[0]
        state["seek"] = {"available": True, "track_token": "current-track-occurrence", "duration_seconds": 120.5}
        payload = self.bridge.state_payload(state)
        self.assertEqual(payload["seek"], state["seek"])
        payload["seek"]["track_token"] = "changed-copy"
        self.assertEqual(state["seek"]["track_token"], "current-track-occurrence")


class MQTTCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = FakeEngine()
        self.bridge = MQTTBridge(self.engine, {}, "http://nas:8097/")

    async def test_retained_commands_cannot_play_or_reset_progress(self):
        for action in (b"play", b"pause", b"reset", b"save_reset_playlist"):
            await self.bridge.handle_message("english_listening/plan_1/action", action, retained=True)
        await self.bridge.handle_message("english_listening/plan_1/set/enabled", b"ON", retained=True)
        self.assertEqual(self.engine.calls, [])

    async def test_ha_birth_requests_rediscovery_even_when_retained(self):
        self.bridge._rediscover = False
        await self.bridge.handle_message("homeassistant/status", b"online", retained=True)
        self.assertTrue(self.bridge._rediscover)
        self.assertEqual(self.engine.calls, [])

    async def test_playlist_change_is_draft_and_reset_is_explicit(self):
        self.bridge.set_catalog([{"uri": "library://playlist/8", "name": "新绘本"}])
        await self.bridge.handle_message("english_listening/plan_2/set/playlist_uri", "新绘本".encode())
        self.assertEqual(self.engine.calls, [("update", "plan_2", "playlist_uri", "library://playlist/8")])
        await self.bridge.handle_message("english_listening/plan_2/action", b"save")
        await self.bridge.handle_message("english_listening/plan_2/action", b"save_reset_playlist")
        self.assertEqual(self.engine.calls[-2:], [("save", "plan_2", False), ("save", "plan_2", True)])

    async def test_invalid_messages_are_visible_and_do_not_reach_engine(self):
        await self.bridge.handle_message("english_listening/plan_1/set/days.mon.minutes", b"NaN")
        await self.bridge.handle_message("english_listening/plan_1/action", b"launch_shell")
        self.assertEqual(self.engine.calls, [])
        self.assertIn("Unknown listening action", self.bridge.state_payload(self.engine.states()[0])["message_label"])

    async def send(self, body, retained=False, plan_id="plan_1"):
        await self.bridge.handle_message(f"english_listening/{plan_id}/action", json.dumps(body).encode(), retained)
        return self.bridge.state_payload(self.engine.get_plan(plan_id))["last_result"]

    async def test_full_save_is_atomic_revision_checked_and_acknowledged(self):
        config = self.engine.get_plan("plan_1")["config"]
        config["name"] = "Evening English"
        config["manual_time_mode"] = "shared"
        result = await self.send({"action": "save", "config": config,
                                  "expected_revision": 1, "reset_progress": False, "request_id": "save-1"})
        self.assertEqual(result, {"request_id": "save-1", "ok": True, "error": "",
                                  "error_message": describe_message("")})
        self.assertEqual(self.engine.calls[0], ("save", "plan_1", False,
                                              {"config": config, "expected_revision": 1, "reset_progress": False}))
        self.assertEqual(self.engine.get_plan("plan_1")["config"]["manual_time_mode"], "shared")
        stale = await self.send({"action": "save", "config": config, "expected_revision": 1, "request_id": "stale"})
        self.assertFalse(stale["ok"])
        self.assertIn("changed", stale["error"])
        self.assertEqual(len(self.engine.calls), 1)

    async def test_duplicate_qos_delivery_is_executed_once(self):
        body = {"action": "save", "config": self.engine.get_plan("plan_1")["config"],
                "expected_revision": 1, "reset_progress": True, "request_id": "same-reset"}
        replies = await asyncio.gather(self.send(body), self.send(body))
        self.assertTrue(all(reply["ok"] for reply in replies))
        self.assertEqual(len(self.engine.calls), 1)
        reused = await self.send({"action": "pause", "request_id": "same-reset"})
        self.assertFalse(reused["ok"])
        self.assertEqual(len(self.engine.calls), 1)

    async def test_json_undo_volume_and_invalid_reset(self):
        before = self.engine.get_plan("plan_1")
        self.assertTrue((await self.send({"action": "undo_skip", "request_id": "undo"}))["ok"])
        self.assertEqual(self.engine.calls, [("command", "plan_1", "undo_skip")])
        self.assertTrue((await self.send({"action": "volume", "value": 0, "request_id": "quiet"}))["ok"])
        self.assertEqual(self.engine.calls[-1], ("volume", "plan_1", 0))
        after = self.engine.get_plan("plan_1")
        self.assertEqual(before["config"], after["config"])
        self.assertEqual(before["draft"], after["draft"])
        self.assertEqual(self.bridge.state_payload(after)["player"]["volume_level"], 0)
        result = await self.send({"action": "reset", "request_id": "unsafe-reset"})
        self.assertFalse(result["ok"])
        self.assertNotIn(("command", "plan_1", "reset"), self.engine.calls)

    async def test_skip_track_is_acknowledged_once(self):
        body = {"action": "skip_track", "track_token": "track-occurrence-1", "request_id": "next-1"}
        replies = await asyncio.gather(self.send(body), self.send(body))
        self.assertTrue(all(reply["ok"] for reply in replies))
        self.assertEqual(self.engine.calls, [("skip_track", "plan_1", "track-occurrence-1")])

    async def test_seek_is_acknowledged_once_and_keeps_plan_configuration(self):
        before = self.engine.get_plan("plan_1")
        body = {"action": "seek", "position_seconds": 135, "track_token": "track-occurrence-1",
                "request_id": "seek-1"}
        replies = await asyncio.gather(self.send(body), self.send(body))
        self.assertTrue(all(reply == {"request_id": "seek-1", "ok": True, "error": "",
                                      "error_message": describe_message("")} for reply in replies))
        self.assertEqual(self.engine.calls, [("seek", "plan_1", 135, "track-occurrence-1")])
        after = self.bridge.state_payload(self.engine.get_plan("plan_1"))
        self.assertEqual(after["message_label"], "Track position updated.")
        self.assertEqual(after["progress"]["position"], 135)
        self.assertEqual(after["config"], before["config"])
        self.assertEqual(after["revision"], before["revision"])
        reused = await self.send({**body, "position_seconds": 10})
        self.assertFalse(reused["ok"])
        self.assertEqual(len(self.engine.calls), 1)

    async def test_seek_invalid_or_retained_requests_do_not_reach_engine(self):
        valid = {"action": "seek", "position_seconds": 0, "track_token": "current-track"}
        invalid = [{"position_seconds": value} for value in (True, False, None, "12", -1, 1.0, 1.5, float("nan"), float("inf"), 10**1000)]
        invalid += [{"track_token": token} for token in (None, "", "  ", 1, "x" * 257)]
        invalid += [{"position_seconds": []}, {"track_token": {}}]
        for index, fields in enumerate(invalid):
            with self.subTest(fields=fields):
                result = await self.send({**valid, **fields, "request_id": f"seek-invalid-{index}"})
                self.assertFalse(result["ok"])
        await self.send({**valid, "request_id": "seek-retained"}, retained=True)
        self.assertEqual(self.engine.calls, [])
        zero = await self.send({**valid, "request_id": "seek-zero"})
        self.assertTrue(zero["ok"])
        self.assertEqual(self.engine.calls, [("seek", "plan_1", 0, "current-track")])

    async def test_stale_seek_failure_is_acknowledged_and_deduplicated(self):
        body = {"action": "seek", "position_seconds": 15, "track_token": "stale-token", "request_id": "seek-stale"}
        first = await self.send(body)
        self.assertFalse(first["ok"])
        self.assertIn("track changed", first["error"])
        self.assertEqual(await self.send(body), first)
        payload = self.bridge.state_payload(self.engine.get_plan("plan_1"))
        self.assertEqual(payload["recent_results"], [first])
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(len(self.engine.seek_attempts), 1)

    async def test_quick_actions_keep_multiple_acknowledgements_for_ha_batching(self):
        await self.send({"action": "pause", "request_id": "pause-first"})
        await self.send({"action": "volume", "value": 44, "request_id": "volume-second"})
        payload = self.bridge.state_payload(self.engine.get_plan("plan_1"))
        self.assertEqual(payload["last_result"]["request_id"], "volume-second")
        self.assertEqual([result["request_id"] for result in payload["recent_results"]],
                         ["pause-first", "volume-second"])
        self.assertTrue(all(result["ok"] for result in payload["recent_results"]))

    async def test_invalid_atomic_save_fields_do_not_reach_engine(self):
        config = self.engine.get_plan("plan_1")["config"]
        cases = [{"action": "save", "config": config},
                 {"action": "save", "config": config, "expected_revision": True},
                 {"action": "save", "config": [], "expected_revision": 1},
                 {"action": "save", "config": config, "expected_revision": 1, "reset_progress": "yes"},
                 {"action": "volume", "value": True}, {"action": "volume", "value": 101},
                 {"action": ["play"]}]
        for index, body in enumerate(cases):
            with self.subTest(body=body):
                result = await self.send({**body, "request_id": f"invalid-{index}"})
                self.assertFalse(result["ok"])
        self.assertEqual(self.engine.calls, [])

    async def test_retained_json_cannot_mutate_or_ack_as_a_new_request(self):
        await self.send({"action": "volume", "value": 50, "request_id": "retained"}, retained=True)
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(self.bridge.state_payload(self.engine.states()[0])["last_result"]["request_id"], "")

    async def test_legacy_volume_is_live_and_manual_mode_is_a_draft(self):
        await self.bridge.handle_message("english_listening/plan_1/set/volume", b"42")
        self.assertEqual(self.engine.calls, [("volume", "plan_1", 42)])
        await self.bridge.handle_message("english_listening/plan_1/set/manual_time_mode", b"Count toward daily target")
        self.assertEqual(self.engine.calls[-1], ("update", "plan_1", "manual_time_mode", "shared"))
        self.assertNotIn("volume", self.engine.get_plan("plan_1")["config"])

    async def test_refresh_players_is_explicit_read_only_and_duplicate_delivery_is_cached(self):
        before = self.engine.states()
        self.assertEqual(self.bridge.state_payload(before[0])["player_options"], [])
        body = {"action": "refresh_players", "request_id": "outputs-1"}
        replies = await asyncio.gather(self.send(body), self.send(body))
        self.assertTrue(all(result["ok"] for result in replies))
        self.assertEqual(self.engine.ma.player_catalog_reads, 1)
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(self.engine.states(), before)
        payload = self.bridge.state_payload(self.engine.get_plan("plan_1"))
        self.assertEqual(payload["player_options"], self.engine.ma.player_catalog)
        self.assertEqual(self.bridge.state_payload(self.engine.get_plan("plan_2"))["player_options"],
                         payload["player_options"])
        payload["player_options"][0]["name"] = "Changed client copy"
        self.assertEqual(self.bridge._player_options[0]["name"], "First speaker")
        self.assertEqual(payload["recent_results"], [replies[0]])

    async def test_failed_player_refresh_preserves_catalog_and_returns_deduplicated_error(self):
        await self.send({"action": "refresh_players", "request_id": "outputs-first"})
        previous = copy.deepcopy(self.bridge._player_options)
        self.engine.ma.player_catalog_error = RuntimeError("Music Assistant is unavailable.")
        body = {"action": "refresh_players", "request_id": "outputs-failed"}
        first = await self.send(body)
        self.assertFalse(first["ok"])
        self.assertIn("unavailable", first["error"])
        self.assertEqual(await self.send(body), first)
        self.assertEqual(self.engine.ma.player_catalog_reads, 2)
        payload = self.bridge.state_payload(self.engine.get_plan("plan_1"))
        self.assertEqual(payload["player_options"], previous)
        self.assertEqual(payload["recent_results"][-1], first)
        self.assertEqual(self.engine.calls, [])

    async def test_retained_refresh_does_not_read_catalog(self):
        await self.send({"action": "refresh_players", "request_id": "outputs-retained"}, retained=True)
        self.assertEqual(self.engine.ma.player_catalog_reads, 0)
        self.assertEqual(self.bridge._player_options, [])

    async def test_volume_routes_to_plan_output_without_leaking_another_device_state(self):
        self.engine.data[1]["config"]["player_id"] = "speaker-two"
        before = self.engine.states()
        self.assertTrue((await self.send({"action": "volume", "value": 7, "request_id": "second-volume"},
                                         plan_id="plan_2"))["ok"])
        self.assertEqual(self.engine.calls, [("volume", "plan_2", 7)])
        first = self.bridge.state_payload(self.engine.get_plan("plan_1"))["player"]
        second = self.bridge.state_payload(self.engine.get_plan("plan_2"))["player"]
        self.assertEqual((first["player_id"], first["volume_level"]), ("speaker-one", 26))
        self.assertEqual((second["player_id"], second["volume_level"]), ("speaker-two", 7))
        self.assertEqual(self.engine.data[1]["config"], before[1]["config"])
        self.assertEqual(self.engine.data[1]["draft"], before[1]["draft"])

    async def test_volume_retains_session_output_after_next_output_was_saved(self):
        state = self.engine.data[1]
        state["session"] = {"status": "paused", "remaining_seconds": 120,
                            "config": copy.deepcopy(state["config"])}
        state["config"]["player_id"] = "speaker-two"
        self.assertTrue((await self.send({"action": "volume", "value": 9, "request_id": "paused-volume"},
                                         plan_id="plan_2"))["ok"])
        payload = self.bridge.state_payload(self.engine.get_plan("plan_2"))
        self.assertEqual(payload["config"]["player_id"], "speaker-two")
        self.assertEqual(payload["player"]["player_id"], "speaker-one")
        self.assertEqual(payload["player"]["volume_level"], 9)
        self.assertEqual(self.engine.players["speaker-two"]["volume_level"], 18)

    async def test_volume_guard_is_forwarded_for_the_expected_actual_output(self):
        result = await self.send({"action": "volume", "value": 17,
                                  "expected_player_id": "speaker-one", "request_id": "guarded-volume"})
        self.assertTrue(result["ok"])
        self.assertEqual(self.engine.volume_expectations, ["speaker-one"])
        self.assertEqual(self.engine.calls, [("volume", "plan_1", 17)])

    async def test_delayed_volume_for_old_output_is_rejected_without_changing_either_device(self):
        self.engine.data[0]["config"]["player_id"] = "speaker-two"
        before = copy.deepcopy(self.engine.players)
        body = {"action": "volume", "value": 100, "expected_player_id": "speaker-one",
                "request_id": "stale-output-volume"}
        first = await self.send(body)
        self.assertFalse(first["ok"])
        self.assertIn("output device changed", first["error"])
        self.assertEqual(await self.send(body), first)
        self.assertEqual(self.engine.players, before)
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(self.engine.volume_expectations, ["speaker-one"])
        self.assertEqual(self.bridge.state_payload(self.engine.get_plan("plan_1"))["recent_results"], [first])

    async def test_invalid_expected_volume_device_is_rejected_before_engine_call(self):
        for index, expected in enumerate((True, False, 1, [], {}, "", "  ", "x" * 257,
                                          "speaker\x00one", "speaker\x7fone", "\nspeaker")):
            with self.subTest(expected=expected):
                result = await self.send({"action": "volume", "value": 12,
                                          "expected_player_id": expected, "request_id": f"invalid-output-{index}"})
                self.assertFalse(result["ok"])
        self.assertEqual(self.engine.calls, [])
        self.assertEqual(self.engine.volume_expectations, [])

    async def test_status_refresh_deduplicates_actual_targets_without_reading_catalog(self):
        state = self.engine.data[1]
        state["config"]["player_id"] = "speaker-two"
        state["session"] = {"status": "paused", "remaining_seconds": 120,
                            "config": {**state["config"], "player_id": "speaker-one"}}
        await self.bridge._refresh_player_states()
        self.assertEqual(self.engine.player_reads, [("plan_1", "speaker-one")])
        state["session"] = None
        self.engine.player_reads.clear()
        await self.bridge._refresh_player_states()
        self.assertEqual(self.engine.player_reads, [("plan_1", "speaker-one"), ("plan_2", "speaker-two")])
        self.assertEqual(self.engine.ma.player_catalog_reads, 0)
        self.assertEqual(self.bridge.state_payload(self.engine.get_plan("plan_1"))["player"]["volume_level"], 26)
        self.assertEqual(self.bridge.state_payload(self.engine.get_plan("plan_2"))["player"]["volume_level"], 18)

    async def test_unavailable_status_is_isolated_and_retains_device_volume(self):
        self.engine.data[1]["config"]["player_id"] = "speaker-two"
        await self.bridge._refresh_player_states()
        original = self.engine.player_state

        async def fail_second(plan_id=None):
            if plan_id == "plan_2":
                raise ConnectionError("Second output is offline.")
            return await original(plan_id=plan_id)

        self.engine.player_state = fail_second
        await self.bridge._refresh_player_states()
        first = self.bridge.state_payload(self.engine.get_plan("plan_1"))["player"]
        second = self.bridge.state_payload(self.engine.get_plan("plan_2"))["player"]
        self.assertIs(first["available"], True)
        self.assertIs(second["available"], False)
        self.assertEqual(second["player_id"], "speaker-two")
        self.assertEqual(second["volume_level"], 18)

    async def test_status_reads_run_concurrently_with_bounded_offline_wait(self):
        self.engine.data[1]["config"]["player_id"] = "speaker-two"
        original = self.engine.player_state
        original_wait_for = asyncio.wait_for
        started = []

        async def slow_first(plan_id=None):
            started.append(plan_id)
            if plan_id == "plan_1":
                await asyncio.Event().wait()
            return await original(plan_id=plan_id)

        async def short_test_timeout(awaitable, timeout):
            self.assertEqual(timeout, 5)
            return await original_wait_for(awaitable, timeout=.01)

        self.engine.player_state = slow_first
        with patch("listening.mqtt_bridge.asyncio.wait_for", side_effect=short_test_timeout):
            await self.bridge._refresh_player_states()
        self.assertEqual(started, ["plan_1", "plan_2"])
        self.assertEqual(self.engine.player_reads, [("plan_2", "speaker-two")])
        self.assertIs(self.bridge.state_payload(self.engine.get_plan("plan_1"))["player"]["available"], False)
        self.assertIs(self.bridge.state_payload(self.engine.get_plan("plan_2"))["player"]["available"], True)

    async def test_status_cache_uses_returned_identity_if_plan_changed_while_polling(self):
        async def changed_target(plan_id=None):
            return copy.deepcopy(self.engine.players["speaker-two"])

        self.engine.player_state = changed_target
        await self.bridge._refresh_player_states()
        payload = self.bridge.state_payload(self.engine.get_plan("plan_1"))
        self.assertEqual(payload["player"]["player_id"], "speaker-one")
        self.assertEqual(payload["player"]["volume_level"], 26)
        self.assertNotIn("speaker-one", self.bridge._players)
        self.assertEqual(self.bridge._players["speaker-two"]["volume_level"], 18)


if __name__ == "__main__":
    unittest.main()
