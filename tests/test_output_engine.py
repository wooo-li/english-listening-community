"""Output ownership across plans, session snapshots and service restarts."""

import copy
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from listening.engine import Engine
from listening.ma import MAError
from listening.mqtt_bridge import save_options
from listening.store import Store


class MultiPlayerMA:
    async def announce(self, player_id, language, cue):
        self.announcements = getattr(self, "announcements", []) + [(player_id, language, cue)]

    def __init__(self):
        self.calls = []
        self.queue_reads = []
        self.serial = 0
        self.player_data = {
            "web-player": {"available": True, "volume_level": 26},
            "zeppelin": {"available": True, "volume_level": 18},
            "kitchen": {"available": False, "volume_level": 12},
        }
        self.queues = {key: {"available": value["available"], "state": "idle",
            "current_item": None, "elapsed_time": 0, "ended": False}
            for key, value in self.player_data.items()}
        self.items = {key: [] for key in self.player_data}
        self.tracks = [{"uri": "library://track/1", "name": "A", "duration": 10},
                       {"uri": "library://track/2", "name": "B", "duration": 10}]

    async def playlist_tracks(self, uri):
        return copy.deepcopy(self.tracks)

    async def queue(self, queue_id):
        self.queue_reads.append(queue_id)
        return copy.deepcopy(self.queues.get(queue_id))

    async def queue_items(self, queue_id):
        return copy.deepcopy(self.items[queue_id])

    async def player(self, player_id):
        if player_id not in self.player_data:
            raise MAError("Unknown player")
        return copy.deepcopy(self.player_data[player_id])

    async def players(self):
        return [{"player_id": key, "name": key, "enabled": True, **copy.deepcopy(value)}
                for key, value in self.player_data.items()]

    async def set_volume(self, player_id, value):
        return await self.call("players/cmd/volume_set", {"player_id": player_id, "volume_level": value})

    async def call(self, command, args):
        self.calls.append((command, copy.deepcopy(args)))
        if command == "players/cmd/volume_set":
            self.player_data[args["player_id"]]["volume_level"] = args["volume_level"]
            return
        player_id = args["queue_id"]
        queue = self.queues[player_id]
        if command == "player_queues/clear":
            self.items[player_id] = []
            queue.update(current_item=None, state="idle", ended=False, elapsed_time=0)
        elif command == "player_queues/play_media":
            self.serial += 1
            self.items[player_id] = [{"queue_item_id": f"{player_id}-{self.serial}-{index}",
                "media_item": {"uri": uri}} for index, uri in enumerate(args["media"])]
            queue["current_item"] = copy.deepcopy(self.items[player_id][0])
        elif command == "player_queues/play_index":
            self.select(player_id, args["index"], args.get("seek_position", 0))
        elif command == "player_queues/pause":
            queue["state"] = "idle"
        elif command == "player_queues/seek":
            queue.update(elapsed_time=args["position"], state="playing")

    def select(self, player_id, index, elapsed=0, state="playing", ended=False):
        self.queues[player_id].update(current_item=copy.deepcopy(self.items[player_id][index]),
            elapsed_time=elapsed, state=state, ended=ended)


class OutputEngineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name)/"plans.sqlite")
        self.ma = MultiPlayerMA()
        self.now = datetime(2026, 11, 9, 17, 50, tzinfo=ZoneInfo("Asia/Singapore"))
        self.mono = 100.0
        self.engine = self.make_engine()
        await self.configure("plan_1", "web-player")
        await self.configure("plan_2", "zeppelin")

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    def make_engine(self, default="web-player"):
        return Engine(self.store, self.ma, default, "Asia/Singapore",
                      now=lambda: self.now, monotonic=lambda: self.mono)

    async def test_device_only_save_preserves_other_settings_and_staged_edits(self):
        before = self.engine.get_plan("plan_1")
        draft = await self.engine.update_draft("plan_1", "name", "Unfinished title")
        request = {"player_id": "zeppelin", "expected_revision": draft["revision"]}
        with self.assertRaises(ValueError):
            save_options({**request, "reset_progress": True})
        with self.assertRaises(ValueError):
            await self.engine.save_plan("plan_1", output_player_id="zeppelin", expected_revision=before["revision"])
        saved = await self.engine.save_plan("plan_1", **save_options(request))
        self.assertEqual(saved["config"], {**before["config"], "player_id": "zeppelin"})
        self.assertEqual(saved["draft"], {**draft["draft"], "player_id": "zeppelin"})
        self.assertEqual(saved["progress"], before["progress"])
        self.assertEqual(saved["session"], before["session"])
        self.assertFalse(self.ma.calls)

    async def test_offline_manual_play_never_queues_audio_on_reconnect(self):
        # A stale available queue must not override the actual speaker.
        self.ma.player_data["zeppelin"]["available"] = False
        before = self.engine.get_plan("plan_2")
        with self.assertRaisesRegex(MAError, "output device is unavailable"):
            await self.engine.command("plan_2", "play")
        self.ma.player_data["zeppelin"]["available"] = True
        await self.engine.player_state("plan_2")
        await self.engine.tick()
        after = self.engine.get_plan("plan_2")
        self.assertEqual(after["session"], before["session"])
        self.assertEqual(after["progress"], before["progress"])
        self.assertFalse(self.ma.calls)
        await self.engine.command("plan_2", "play")
        self.assertTrue(any(name == "player_queues/play_index" for name, _ in self.ma.calls))

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)
        self.mono += seconds

    async def configure(self, plan_id, player_id, **extra):
        config = self.engine.get_plan(plan_id)["config"]
        config.update(playlist_uri="library://playlist/1", player_id=player_id,
                      track_repeats=2, group_rounds=2, **extra)
        return await self.engine.save_plan(plan_id, config=config)

    async def test_paused_output_save_retargets_session_silently_and_preserves_progress(self):
        await self.engine.command("plan_1", "play")
        self.advance(4)
        self.ma.select("web-player", 0, 4)
        await self.engine.command("plan_1", "pause")
        before = self.engine.get_plan("plan_1")
        calls = len(self.ma.calls)
        after = await self.configure("plan_1", "zeppelin")
        self.assertEqual(len(self.ma.calls), calls)
        self.assertEqual(after["config"]["player_id"], "zeppelin")
        self.assertEqual(after["session_config"]["player_id"], "zeppelin")
        self.assertEqual(after["player"]["player_id"], "zeppelin")
        self.assertEqual(after["progress"], before["progress"])
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        await self.engine.command("plan_1", "play")
        self.assertTrue(all(args.get("queue_id", "zeppelin") == "zeppelin"
                            for _, args in self.ma.calls[calls:]))
        self.assertEqual(self.ma.queues["zeppelin"]["elapsed_time"], 4)
        self.assertEqual(after["playback_state"], "Paused")

    async def test_new_session_uses_saved_device_without_setting_its_volume(self):
        await self.engine.command("plan_1", "play")
        await self.engine.command("plan_1", "pause")
        await self.configure("plan_1", "zeppelin")
        self.engine._state("plan_1")["session"].update(status="ended", remaining_seconds=0)
        calls = len(self.ma.calls)
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.engine.get_plan("plan_1")["player"]["player_id"], "zeppelin")
        self.assertTrue(all(args["queue_id"] == "zeppelin" for _, args in self.ma.calls[calls:]))
        self.assertEqual(self.ma.player_data["zeppelin"]["volume_level"], 18)

    async def test_starting_another_plan_pauses_owned_device_then_uses_its_target(self):
        await self.engine.command("plan_1", "play")
        count = len(self.ma.calls)
        await self.engine.command("plan_2", "play")
        calls = self.ma.calls[count:]
        self.assertEqual(calls[0], ("player_queues/pause", {"queue_id": "web-player"}))
        self.assertTrue(all(args["queue_id"] == "zeppelin" for _, args in calls[1:]))
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")
        self.assertEqual(self.engine.get_plan("plan_2")["playback_state"], "Playing")

    async def test_offline_target_does_not_fall_back_or_pause_other_plan(self):
        await self.engine.command("plan_1", "play")
        self.ma.player_data["kitchen"]["available"] = True
        await self.configure("plan_2", "kitchen")
        self.ma.player_data["kitchen"]["available"] = False
        count = len(self.ma.calls)
        with self.assertRaises(MAError):
            await self.engine.command("plan_2", "play")
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Playing")
        self.assertEqual(self.engine.get_plan("plan_2")["config"]["player_id"], "kitchen")

    async def test_status_volume_and_availability_are_isolated_by_device(self):
        first = await self.engine.player_state("plan_1")
        second = await self.engine.player_state("plan_2")
        self.assertEqual((first["player_id"], first["volume_level"]), ("web-player", 26))
        self.assertEqual((second["player_id"], second["volume_level"]), ("zeppelin", 18))
        await self.engine.set_volume(31, "plan_2")
        self.assertEqual(self.ma.calls[-1], ("players/cmd/volume_set", {"player_id": "zeppelin", "volume_level": 31}))
        self.ma.player_data["kitchen"]["available"] = True
        await self.configure("plan_2", "kitchen")
        self.ma.player_data["kitchen"]["available"] = False
        await self.engine.player_state("plan_2")
        self.assertFalse(self.engine.get_plan("plan_2")["player"]["available"])
        self.assertTrue(self.engine.get_plan("plan_1")["player"]["available"])
        self.assertEqual(self.engine.get_plan("plan_1")["player"]["volume_level"], 26)
        self.assertEqual(self.ma.player_data["web-player"]["volume_level"], 26)

    async def test_live_volume_seek_poll_and_pause_use_immediately_switched_output(self):
        await self.engine.command("plan_2", "play")
        await self.configure("plan_2", "web-player")
        await self.engine.set_volume(23, "plan_2")
        self.assertEqual(self.ma.calls[-1][1]["player_id"], "web-player")
        token = self.engine.get_plan("plan_2")["seek"]["track_token"]
        await self.engine.seek("plan_2", 4, token)
        self.assertEqual(self.ma.calls[-1], ("player_queues/seek", {"queue_id": "web-player", "position": 4}))
        reads = len(self.ma.queue_reads)
        await self.engine.tick()
        await self.engine.command("plan_2", "pause")
        self.assertTrue(all(player == "web-player" for player in self.ma.queue_reads[reads:]))
        self.assertEqual(self.ma.calls[-1], ("player_queues/pause", {"queue_id": "web-player"}))

    async def test_restart_recovery_uses_switched_output_after_default_change(self):
        await self.engine.command("plan_2", "play")
        self.advance(3)
        self.ma.select("zeppelin", 0, 3)
        await self.engine.tick()
        await self.configure("plan_2", "web-player")
        self.ma.queues["zeppelin"].update(state="playing", current_item={"queue_item_id": "foreign"})
        count = len(self.ma.calls)
        reloaded = self.make_engine(default="kitchen")
        await reloaded.tick()
        self.assertEqual(self.ma.calls[count:], [("player_queues/pause", {"queue_id": "web-player"})])
        self.assertEqual(self.ma.queues["zeppelin"]["state"], "playing")
        self.assertEqual(reloaded.get_plan("plan_2")["player"]["player_id"], "web-player")
        await reloaded.command("plan_2", "play")
        self.assertEqual(self.ma.calls[-1][1]["queue_id"], "web-player")

    async def test_scheduled_start_uses_its_plan_device_and_does_not_touch_default(self):
        await self.configure("plan_2", "zeppelin", enabled=True)
        self.ma.queues["web-player"].update(state="playing", current_item={"queue_item_id": "foreign"})
        self.now = self.now.replace(hour=18, minute=0)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_2")["session"]["kind"], "scheduled")
        self.assertTrue(all(args["queue_id"] == "zeppelin" for _, args in self.ma.calls))
        self.assertEqual(self.ma.queues["web-player"]["state"], "playing")

    async def test_batch_continuation_uses_switched_session_device(self):
        await self.configure("plan_2", "zeppelin")
        with patch("listening.engine.BATCH_SIZE", 1):
            await self.engine.command("plan_2", "play")
            await self.configure("plan_2", "web-player")
            self.advance(10)
            self.ma.select("web-player", 0, elapsed=0, state="idle", ended=True)
            count = len(self.ma.calls)
            await self.engine.tick()
        self.assertIsNotNone(self.engine._active)
        self.assertEqual(self.engine._active["player_id"], "web-player")
        self.assertTrue(all(args["queue_id"] == "web-player" for _, args in self.ma.calls[count:]))
        self.assertEqual(self.engine.get_plan("plan_2")["progress"]["repeat_index"], 1)

    async def test_legacy_records_are_migrated_without_audio_or_losing_progress(self):
        await self.engine.command("plan_1", "play")
        self.advance(6)
        self.ma.select("web-player", 0, 6)
        await self.engine.tick()
        for plan_id in ("plan_1", "plan_2", "plan_3"):
            state = self.store.get("plan:"+plan_id)
            for key in ("config", "draft"):
                state[key].pop("player_id", None)
            if state.get("session"):
                state["session"]["config"].pop("player_id", None)
            self.store.set("plan:"+plan_id, state)
        active = self.store.get("engine:active")
        active.pop("player_id", None)
        active["config"].pop("player_id", None)
        self.store.set("engine:active", active)
        count = len(self.ma.calls)
        reloaded = self.make_engine()
        self.assertEqual(len(self.ma.calls), count)
        self.assertTrue(all(p["config"]["player_id"] == "web-player" for p in reloaded.states()))
        self.assertEqual(reloaded.get_plan("plan_1")["progress"]["position"], 6)
        self.assertEqual(reloaded.get_plan("plan_1")["session_config"]["player_id"], "web-player")
        await reloaded.tick()
        self.assertEqual(self.ma.calls[-1], ("player_queues/pause", {"queue_id": "web-player"}))

    async def test_legacy_client_save_preserves_output_and_invalid_ids_are_rejected(self):
        config = self.engine.get_plan("plan_2")["config"]
        config.pop("player_id")
        config["name"] = "Updated by old client"
        saved = await self.engine.save_plan("plan_2", config=config)
        self.assertEqual(saved["config"]["player_id"], "zeppelin")
        for invalid in (None, "", " ", True, 4, "bad\nplayer", "bad\x7fplayer", "a"*257):
            with self.subTest(invalid=invalid):
                config["player_id"] = invalid
                with self.assertRaisesRegex(ValueError, "output device"):
                    await self.engine.save_plan("plan_2", config=config)
        self.assertEqual(self.engine.get_plan("plan_2")["config"]["player_id"], "zeppelin")

    async def test_output_change_requires_known_online_enabled_player_and_catalog_success(self):
        await self.engine.command("plan_1", "play")
        before = self.engine.get_plan("plan_1")
        count = len(self.ma.calls)
        for player_id in ("unknown", "kitchen"):
            config = copy.deepcopy(before["config"])
            config["player_id"] = player_id
            with self.assertRaisesRegex(ValueError, "online, enabled"):
                await self.engine.save_plan("plan_1", config=config)
            self.assertEqual(self.engine.get_plan("plan_1")["config"], before["config"])
        original = self.ma.players
        async def disabled():
            return [{"player_id": "zeppelin", "available": True, "enabled": False}]
        self.ma.players = disabled
        config["player_id"] = "zeppelin"
        with self.assertRaisesRegex(ValueError, "online, enabled"):
            await self.engine.save_plan("plan_1", config=config)
        async def fail():
            raise MAError("Catalog unreachable")
        self.ma.players = fail
        with self.assertRaises(MAError):
            await self.engine.save_plan("plan_1", config=config)
        self.assertEqual(self.engine.get_plan("plan_1")["config"], before["config"])
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Playing")
        self.assertEqual(len(self.ma.calls), count)
        # Unchanged output stays valid even when missing/offline, and editing
        # another setting does not require the discovery service to respond.
        unchanged = copy.deepcopy(before["config"])
        unchanged["name"] = "Updated while discovery is unavailable"
        await self.engine.save_plan("plan_1", config=unchanged)
        self.assertEqual(self.engine.get_plan("plan_1")["config"]["player_id"], "web-player")
        self.ma.players = original

    async def test_offline_recovery_blocks_new_outputs_and_reset_until_old_queue_is_paused(self):
        await self.configure("plan_2", "zeppelin", enabled=True)
        await self.engine.command("plan_1", "play")
        self.advance(6)
        self.ma.select("web-player", 0, 6)
        await self.engine.tick()
        # The process exits without a graceful pause while A becomes unreachable.
        self.ma.queues["web-player"]["available"] = False
        self.engine = self.make_engine()
        original_active = self.store.get("engine:active")
        count = len(self.ma.calls)
        config = self.engine.get_plan("plan_1")["config"]
        config.update(name="Saved while receiver is offline", player_id="zeppelin")
        with self.assertRaisesRegex(MAError, "still being recovered"):
            await self.engine.save_plan("plan_1", config=config)
        self.assertEqual(self.engine.get_plan("plan_1")["session_config"]["player_id"], "web-player")
        for plan_id, action in (("plan_1", "play"), ("plan_2", "play"), ("plan_1", "reset")):
            with self.assertRaisesRegex(MAError, "still being recovered"):
                await self.engine.command(plan_id, action)
        with self.assertRaisesRegex(MAError, "still being recovered"):
            await self.engine.save_plan("plan_1", config=config, reset_progress=True)
        changed_playlist = copy.deepcopy(config)
        changed_playlist["playlist_uri"] = "library://playlist/2"
        with self.assertRaisesRegex(MAError, "still being recovered"):
            await self.engine.save_plan("plan_1", config=changed_playlist, reset_playlist=True)
        self.now = self.now.replace(hour=18, minute=0)
        await self.engine.tick()
        self.assertIsNone(self.engine._active)
        self.assertIsNotNone(self.engine._pending_recovery)
        self.assertEqual(self.store.get("engine:active")["identifiers"], original_active["identifiers"])
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 6)
        self.assertEqual(len(self.ma.calls), count)
        # Once A is reachable its owned stream is paused first; the explicit
        # start of B then owns a distinct durable record that later ticks retain.
        self.ma.queues["web-player"]["available"] = True
        await self.engine.tick()
        self.assertIsNone(self.engine._pending_recovery)
        self.assertEqual(self.ma.calls[count:], [("player_queues/pause", {"queue_id": "web-player"})])
        await self.engine.command("plan_2", "play")
        count = len(self.ma.calls)
        await self.engine.tick()
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(self.engine._active["player_id"], "zeppelin")
        self.assertEqual(self.store.get("engine:active")["player_id"], "zeppelin")

    async def test_late_volume_request_cannot_write_old_device_volume_to_new_output(self):
        await self.engine.command("plan_1", "play")
        await self.configure("plan_1", "zeppelin")
        # A request created on Chrome reaches the service after Save transfers
        # that same session to a new output.
        count = len(self.ma.calls)
        with self.assertRaisesRegex(ValueError, "output device changed"):
            await self.engine.set_volume(100, plan_id="plan_1", expected_player_id="web-player")
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(self.ma.player_data["zeppelin"]["volume_level"], 18)
        await self.engine.set_volume(23, plan_id="plan_1", expected_player_id="zeppelin")
        self.assertEqual(self.ma.calls[-1], ("players/cmd/volume_set", {"player_id": "zeppelin", "volume_level": 23}))
        self.assertEqual(self.ma.player_data["web-player"]["volume_level"], 26)

    async def test_volume_identity_is_validated_and_legacy_requests_remain_supported(self):
        count = len(self.ma.calls)
        for invalid in ("", " ", True, 4, "bad\nplayer", "a"*257):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "current output device"):
                    await self.engine.set_volume(10, "plan_1", expected_player_id=invalid)
        self.assertEqual(len(self.ma.calls), count)
        await self.engine.set_volume(15, "plan_2")
        self.assertEqual(self.ma.calls[-1], ("players/cmd/volume_set", {"player_id": "zeppelin", "volume_level": 15}))

    async def test_playing_save_stops_original_before_continuing_same_session_on_new_output(self):
        await self.configure("plan_1", "web-player", resume="restart_track")
        await self.engine.command("plan_1", "play")
        self.advance(4)
        self.ma.select("web-player", 0, 4)
        original = self.engine.get_plan("plan_1")
        count = len(self.ma.calls)
        config = {**original["config"], "player_id": "zeppelin", "track_repeats": 5, "name": "New name"}
        saved = await self.engine.save_plan("plan_1", config=config, expected_revision=original["revision"])
        calls = self.ma.calls[count:]
        self.assertEqual(calls[0], ("player_queues/pause", {"queue_id": "web-player"}))
        self.assertTrue(all(args["queue_id"] == "zeppelin" for _, args in calls[1:]))
        self.assertEqual(saved["playback_state"], "Playing")
        self.assertEqual(saved["session"]["id"], original["session"]["id"])
        self.assertEqual(saved["session"]["allocated_seconds"], original["session"]["allocated_seconds"])
        self.assertEqual(saved["session"]["remaining_seconds"], original["session"]["remaining_seconds"]-4)
        self.assertEqual(saved["session_config"]["track_repeats"], 2)
        self.assertEqual(saved["config"]["track_repeats"], 5)
        self.assertEqual(saved["progress"]["position"], 4)
        self.assertEqual(saved["progress"]["repeat_index"], original["progress"]["repeat_index"])
        self.assertEqual(saved["progress"]["round_index"], original["progress"]["round_index"])
        self.assertEqual(self.ma.queues["zeppelin"]["elapsed_time"], 4)
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")
        self.assertEqual(self.ma.player_data["zeppelin"]["volume_level"], 18)
        self.assertEqual(self.store.get("engine:active")["player_id"], "zeppelin")

    async def test_handoff_does_not_charge_time_spent_preparing_the_new_stream(self):
        await self.engine.command("plan_1", "play")
        self.advance(3)
        self.ma.select("web-player", 0, 3)
        original_call = self.ma.call
        async def slow(command, args):
            if command == "player_queues/play_media" and args["queue_id"] == "zeppelin":
                self.advance(20)
            return await original_call(command, args)
        self.ma.call = slow
        saved = await self.configure("plan_1", "zeppelin")
        self.assertEqual(saved["session"]["remaining_seconds"], 1800-3)
        self.advance(2)
        self.ma.select("zeppelin", 0, 5)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1800-5)

    async def test_paused_handoff_does_not_interrupt_another_active_plan(self):
        await self.engine.command("plan_1", "play")
        self.advance(2);self.ma.select("web-player", 0, 2)
        await self.engine.command("plan_1", "pause")
        await self.engine.command("plan_2", "play")
        count = len(self.ma.calls)
        saved = await self.configure("plan_1", "zeppelin")
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(saved["playback_state"], "Paused")
        self.assertEqual(saved["player"]["player_id"], "zeppelin")
        self.assertEqual(self.engine.get_plan("plan_2")["playback_state"], "Playing")

    async def test_skipped_session_retargets_without_undoing_skip_or_starting_audio(self):
        await self.engine.command("plan_1", "play")
        self.advance(3);self.ma.select("web-player", 0, 3)
        await self.engine.command("plan_1", "skip_today")
        before = self.engine.get_plan("plan_1");count = len(self.ma.calls)
        saved = await self.configure("plan_1", "zeppelin")
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(saved["playback_state"], "Skipped today")
        self.assertEqual(saved["actions"], ["undo_skip"])
        self.assertEqual(saved["session_config"]["player_id"], "zeppelin")
        self.assertEqual(saved["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        await self.engine.command("plan_1", "undo_skip")
        self.assertEqual(len(self.ma.calls), count)
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.ma.calls[-1][1]["queue_id"], "zeppelin")

    async def test_legacy_saved_and_session_output_mismatch_is_reconciled_on_save(self):
        await self.engine.command("plan_1", "play")
        await self.engine.command("plan_1", "pause")
        state = self.engine._state("plan_1")
        state["config"]["player_id"] = state["draft"]["player_id"] = "zeppelin"
        count = len(self.ma.calls)
        saved = await self.engine.save_plan("plan_1", config=state["config"])
        self.assertEqual(saved["session_config"]["player_id"], "zeppelin")
        self.assertEqual(len(self.ma.calls), count)

    async def test_busy_destination_and_stale_save_leave_original_playing_unchanged(self):
        await self.engine.command("plan_1", "play")
        before = self.engine.get_plan("plan_1")
        config = {**before["config"], "player_id": "zeppelin"}
        count = len(self.ma.calls)
        self.ma.queues["zeppelin"].update(state="playing", current_item={"queue_item_id": "foreign"})
        with self.assertRaisesRegex(MAError, "busy with other audio"):
            await self.engine.save_plan("plan_1", config=config, expected_revision=before["revision"])
        with self.assertRaisesRegex(ValueError, "changed on another device"):
            await self.engine.save_plan("plan_1", config=config, expected_revision=before["revision"]-1)
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(self.engine.get_plan("plan_1")["config"], before["config"])
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Playing")

    async def test_unconfirmed_source_stop_keeps_old_output_and_blocks_other_playback(self):
        await self.engine.command("plan_1", "play")
        self.advance(4);self.ma.select("web-player", 0, 4)
        original_call = self.ma.call
        async def ignore_pause(command, args):
            if command == "player_queues/pause":
                self.ma.calls.append((command, copy.deepcopy(args)))
                return
            return await original_call(command, args)
        self.ma.call = ignore_pause
        count = len(self.ma.calls)
        with patch.object(self.engine, "_quiet_output", AsyncMock(return_value=None)):
            with self.assertRaisesRegex(MAError, "did not confirm it stopped"):
                await self.configure("plan_1", "zeppelin")
            self.assertEqual(self.engine.get_plan("plan_1")["config"]["player_id"], "web-player")
            self.assertEqual(self.store.get("engine:active")["player_id"], "web-player")
            with self.assertRaisesRegex(MAError, "still being recovered"):
                await self.engine.command("plan_2", "play")
        self.assertTrue(all(args["queue_id"] == "web-player" for _, args in self.ma.calls[count:]))
        self.ma.call = original_call
        await self.engine.tick()
        self.assertIsNone(self.engine._pending_recovery)
        await self.engine.command("plan_2", "play")
        self.assertEqual(self.engine._active["player_id"], "zeppelin")

    async def test_unavailable_source_cannot_be_abandoned_for_another_device(self):
        await self.engine.command("plan_1", "play")
        self.ma.queues["web-player"]["available"] = False
        count = len(self.ma.calls)
        with self.assertRaisesRegex(MAError, "current output is unavailable"):
            await self.configure("plan_1", "zeppelin")
        self.assertEqual(len(self.ma.calls), count)
        self.assertIsNotNone(self.engine._pending_recovery)
        self.assertEqual(self.engine.get_plan("plan_1")["config"]["player_id"], "web-player")
        with self.assertRaisesRegex(MAError, "still being recovered"):
            await self.engine.command("plan_2", "play")

    async def test_destination_load_failure_saves_new_target_paused_and_keeps_budget(self):
        await self.engine.command("plan_1", "play")
        self.advance(4);self.ma.select("web-player", 0, 4)
        original_call = self.ma.call
        async def fail_load(command, args):
            if command == "player_queues/play_media" and args["queue_id"] == "zeppelin":
                raise MAError("Load failed")
            return await original_call(command, args)
        self.ma.call = fail_load
        with self.assertRaisesRegex(MAError, "Plan saved, but"):
            await self.configure("plan_1", "zeppelin")
        saved = self.engine.get_plan("plan_1")
        self.assertEqual(saved["config"]["player_id"], "zeppelin")
        self.assertEqual(saved["session_config"]["player_id"], "zeppelin")
        self.assertEqual(saved["playback_state"], "Paused")
        self.assertEqual(saved["progress"]["position"], 4)
        self.assertEqual(saved["session"]["remaining_seconds"], 1796)
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")
        self.assertIsNone(self.engine._active)
        self.ma.call = original_call
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.ma.queues["zeppelin"]["elapsed_time"], 4)

    async def test_start_error_after_audio_started_is_paused_before_error_is_returned(self):
        await self.engine.command("plan_1", "play")
        original_call = self.ma.call
        async def uncertain_start(command, args):
            result = await original_call(command, args)
            if command == "player_queues/play_index" and args["queue_id"] == "zeppelin":
                raise MAError("Reply lost after starting")
            return result
        self.ma.call = uncertain_start
        with self.assertRaisesRegex(MAError, "Plan saved, but"):
            await self.configure("plan_1", "zeppelin")
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")
        self.assertEqual(self.ma.queues["zeppelin"]["state"], "idle")
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")
        self.assertIsNone(self.engine._pending_recovery)

    async def test_uncertain_new_stream_is_durably_recovered_before_any_restart(self):
        await self.engine.command("plan_1", "play")
        original_call = self.ma.call
        async def uncertain_start(command, args):
            result = await original_call(command, args)
            if command == "player_queues/play_index" and args["queue_id"] == "zeppelin":
                self.ma.queues["zeppelin"]["available"] = False
                raise MAError("Output disconnected after starting")
            return result
        self.ma.call = uncertain_start
        with self.assertRaisesRegex(MAError, "Plan saved, but"):
            await self.configure("plan_1", "zeppelin")
        self.assertEqual(self.store.get("engine:active")["player_id"], "zeppelin")
        self.assertTrue(self.store.get("engine:active")["require_stop_confirmation"])
        self.engine = self.make_engine()
        with self.assertRaisesRegex(MAError, "still being recovered"):
            await self.engine.command("plan_1", "play")
        self.ma.call = original_call;self.ma.queues["zeppelin"]["available"] = True
        await self.engine.tick()
        self.assertEqual(self.ma.queues["zeppelin"]["state"], "idle")
        self.assertIsNone(self.engine._pending_recovery)
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")

    async def test_output_save_at_eof_retains_occurrence_and_replays_playable_tail(self):
        await self.engine.command("plan_1", "play")
        self.advance(10);self.ma.select("web-player", 0, 10)
        saved = await self.configure("plan_1", "zeppelin")
        self.assertEqual(saved["progress"]["track_index"], 0)
        self.assertEqual(saved["progress"]["repeat_index"], 0)
        self.assertEqual(saved["progress"]["position"], 9)
        self.assertEqual(self.ma.queues["zeppelin"]["elapsed_time"], 9)
        self.assertEqual(saved["session"]["remaining_seconds"], 1790)

    async def test_exhausted_budget_during_source_pause_does_not_start_new_output(self):
        await self.engine.command("plan_1", "play")
        self.engine._state("plan_1")["session"]["remaining_seconds"] = 2
        self.advance(2);self.ma.select("web-player", 0, 2)
        count = len(self.ma.calls)
        saved = await self.configure("plan_1", "zeppelin")
        self.assertEqual(saved["playback_state"], "Session ended")
        self.assertEqual(saved["session"]["remaining_seconds"], 0)
        self.assertEqual(self.ma.calls[count:], [("player_queues/pause", {"queue_id": "web-player"})])

    async def test_destination_started_by_another_controller_during_old_pause_is_not_cleared(self):
        await self.engine.command("plan_1", "play")
        original_call = self.ma.call
        async def raced(command, args):
            result = await original_call(command, args)
            if command == "player_queues/pause" and args["queue_id"] == "web-player":
                self.ma.queues["zeppelin"].update(state="playing", current_item={"queue_item_id": "foreign"})
            return result
        self.ma.call = raced;count = len(self.ma.calls)
        with self.assertRaisesRegex(MAError, "Plan saved, but"):
            await self.configure("plan_1", "zeppelin")
        self.assertEqual(self.ma.calls[count:], [("player_queues/pause", {"queue_id": "web-player"})])
        self.assertEqual(self.ma.queues["zeppelin"]["current_item"]["queue_item_id"], "foreign")
        self.assertEqual(self.ma.queues["zeppelin"]["state"], "playing")
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")
        self.assertIsNone(self.engine._pending_recovery)

    async def test_final_checkpoint_error_after_confirmed_stop_converges_to_paused(self):
        await self.engine.command("plan_1", "play")
        self.advance(4);self.ma.select("web-player", 0, 4)
        checkpoint = self.engine._checkpoint_output_change
        calls = 0
        def changed(state, active, queue):
            nonlocal calls
            calls += 1
            if calls == 2:
                state["progress"]["position"] = 999
                raise MAError("Final item changed")
            return checkpoint(state, active, queue)
        with patch.object(self.engine, "_checkpoint_output_change", changed):
            with self.assertRaisesRegex(MAError, "final track position changed"):
                await self.configure("plan_1", "zeppelin")
        saved = self.engine.get_plan("plan_1")
        self.assertEqual(saved["playback_state"], "Paused")
        self.assertEqual(saved["config"]["player_id"], "web-player")
        self.assertEqual(saved["progress"]["position"], 4)
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")
        self.assertIsNone(self.engine._active)
        self.assertIsNone(self.store.get("engine:active"))

    async def test_unknown_source_stop_state_is_never_treated_as_quiet(self):
        for unknown in (None, "unknown", "off"):
            with self.subTest(state=unknown):
                self.ma = MultiPlayerMA();self.engine = self.make_engine()
                self.engine._pending_recovery = None;self.store.delete("engine:active")
                state = self.engine._state("plan_1")
                state["config"]["player_id"] = "web-player";state["session"] = None
                await self.engine.command("plan_1", "play")
                original_call = self.ma.call
                async def uncertain(command, args):
                    result = await original_call(command, args)
                    if command == "player_queues/pause":self.ma.queues["web-player"]["state"] = unknown
                    return result
                self.ma.call = uncertain;count = len(self.ma.calls)
                with patch("listening.engine.asyncio.sleep", AsyncMock()):
                    with self.assertRaisesRegex(MAError, "did not confirm it stopped"):
                        await self.configure("plan_1", "zeppelin")
                self.assertEqual(self.ma.calls[count:], [("player_queues/pause", {"queue_id": "web-player"})])
                self.assertIsNotNone(self.engine._pending_recovery)

    async def test_uncertain_destination_load_has_durable_intent_and_requires_quiet_recovery(self):
        await self.engine.command("plan_1", "play")
        original_call = self.ma.call
        async def uncertain_load(command, args):
            result = await original_call(command, args)
            if command == "player_queues/play_media" and args["queue_id"] == "zeppelin":
                self.assertTrue(self.store.get("engine:active")["require_stop_confirmation"])
                self.ma.queues["zeppelin"]["state"] = "playing"
                raise MAError("Lost response after loading")
            return result
        self.ma.call = uncertain_load
        with self.assertRaisesRegex(MAError, "Plan saved, but"):
            await self.configure("plan_1", "zeppelin")
        recovered = self.store.get("engine:active")
        self.assertEqual(recovered["player_id"], "zeppelin")
        self.assertEqual(recovered["identifiers"], [])
        self.assertTrue(recovered["require_stop_confirmation"])
        self.ma.call = original_call;self.engine = self.make_engine()
        with patch("listening.engine.asyncio.sleep", AsyncMock()):
            with self.assertRaisesRegex(MAError, "still being recovered"):
                await self.engine.command("plan_2", "play")
        self.ma.queues["zeppelin"]["state"] = "idle"
        await self.engine.tick()
        self.assertIsNone(self.engine._pending_recovery)
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")

    async def test_handoff_start_is_persisted_with_stop_confirmation_before_play_request(self):
        await self.engine.command("plan_1", "play")
        original_call = self.ma.call
        class Crash(BaseException):pass
        async def crashed(command, args):
            result = await original_call(command, args)
            if command == "player_queues/play_index" and args["queue_id"] == "zeppelin":
                persisted = self.store.get("engine:active")
                self.assertTrue(persisted["require_stop_confirmation"])
                self.assertTrue(persisted["identifiers"])
                raise Crash()
            return result
        self.ma.call = crashed
        with self.assertRaises(Crash):
            await self.configure("plan_1", "zeppelin")
        self.engine = self.make_engine();self.ma.call = original_call
        with patch.object(self.engine, "_quiet_output", AsyncMock(return_value=None)):
            await self.engine.tick()
            self.assertIsNotNone(self.engine._pending_recovery)
            self.assertIsNotNone(self.store.get("engine:active"))
        await self.engine.tick()
        self.assertIsNone(self.engine._pending_recovery)
