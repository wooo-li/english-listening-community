"""Receiver admission, observed audio accounting and durable loss recovery."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from listening.engine import Engine
from listening.ma import MAError
from listening.store import Store
from test_output_engine import MultiPlayerMA


class ManagedReceiver:
    """Renderer evidence is independent of MA's queue clock."""

    async def announce(self, player_id, language, cue):
        self.announcements = getattr(self, "announcements", []) + [(player_id, language, cue)]

    def __init__(self, ma):
        self.ma = ma
        self.generation = "generation-1"
        self.online = True
        self.permit = None
        self.amount = 0.0
        self.stream_drained = False
        self.serial = 0
        self.preparing = asyncio.Event()
        self.allow_prepare = asyncio.Event()
        self.allow_prepare.set()

    def is_managed(self, player_id):
        return player_id == "web-player"

    def ready(self, player_id, generation=None):
        return self.online and (generation is None or generation == self.generation)

    async def prepare_start(self, player_id, plan_id, session_id, attempt_id):
        if not self.online:
            raise MAError("Receiver offline")
        self.preparing.set()
        await self.allow_prepare.wait()
        self.serial += 1
        self.permit = "permit-"+str(self.serial)
        self.amount = 0.0
        self.stream_drained = False
        self.ma.calls.append(("receiver/permit_ack", {"permit_id": self.permit}))
        return {"generation": self.generation, "permit_id": self.permit}

    def rendered_seconds(self, player_id, generation, permit_id):
        return self.amount if self.online and generation == self.generation and permit_id == self.permit else 0.0

    def drained(self, player_id, generation, permit_id):
        return bool(self.online and generation == self.generation and permit_id == self.permit
                    and self.stream_drained)

    async def revoke(self, player_id, generation, permit_id):
        if generation == self.generation and permit_id == self.permit:
            self.ma.calls.append(("receiver/revoked", {"permit_id": permit_id}))
            self.permit = None
            self.amount = 0.0


class ManagedOutputTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name)/"plans.sqlite")
        self.ma = MultiPlayerMA()
        self.now = datetime(2026, 11, 9, 18, 0, tzinfo=ZoneInfo("Asia/Singapore"))
        self.mono = 100.0
        self.receiver = ManagedReceiver(self.ma)
        self.engine = self.make_engine()
        await self.configure("plan_1", "web-player")
        await self.configure("plan_2", "zeppelin")

    def make_engine(self):
        engine = Engine(self.store, self.ma, "web-player", "Asia/Singapore",
                        now=lambda: self.now, monotonic=lambda: self.mono)
        engine.managed_outputs = self.receiver
        return engine

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    async def configure(self, plan_id="plan_1", player_id="web-player", **changes):
        config = self.engine.get_plan(plan_id)["config"]
        config.update(playlist_uri="library://playlist/1", player_id=player_id,
                      track_repeats=2, group_rounds=2)
        config.update(changes)
        return await self.engine.save_plan(plan_id, config=config)

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)
        self.mono += seconds

    async def start_observed(self, seconds=4):
        await self.engine.command("plan_1", "play")
        self.advance(seconds)
        self.receiver.amount = float(seconds)
        self.ma.select("web-player", 0, seconds)
        await self.engine.tick()

    async def test_unready_receiver_rejects_all_start_paths_before_queue_mutation(self):
        self.receiver.online = False
        with self.assertRaisesRegex(MAError, "enable audio"):
            await self.engine.command("plan_1", "play")
        self.assertEqual(self.ma.calls, [])
        await self.configure(enabled=True)
        self.advance(86400)
        await self.engine.tick()
        self.assertEqual(self.ma.calls, [])
        self.assertEqual(self.engine.get_plan("plan_1")["status"], "Session could not start")

    async def test_offline_receiver_does_not_interrupt_another_output(self):
        await self.engine.command("plan_2", "play")
        before = list(self.ma.calls)
        self.receiver.online = False
        with self.assertRaises(MAError):
            await self.engine.command("plan_1", "play")
        self.assertEqual(self.ma.calls, before)
        self.assertEqual(self.ma.queues["zeppelin"]["state"], "playing")

    async def test_permit_ack_precedes_first_play_command(self):
        self.receiver.allow_prepare.clear()
        start = asyncio.create_task(self.engine.command("plan_1", "play"))
        await self.receiver.preparing.wait()
        self.assertFalse(any(command == "player_queues/play_index" for command, _ in self.ma.calls))
        self.receiver.allow_prepare.set()
        await start
        commands = [command for command, _ in self.ma.calls]
        self.assertLess(commands.index("receiver/permit_ack"), commands.index("player_queues/play_index"))

    async def test_ma_clock_without_rendering_never_moves_learning_or_budget(self):
        await self.engine.command("plan_1", "play")
        before = self.engine.get_plan("plan_1")
        self.advance(8)
        self.ma.select("web-player", 0, 8)
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"]["position"], 0)
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(after["status"], "Waiting for receiver audio — listening timer paused")
        self.assertNotEqual(self.engine._active.get("logged_observed_state"), "playing")

    async def test_bookmark_and_time_are_capped_by_renderer_evidence(self):
        await self.engine.command("plan_1", "play")
        before = self.engine.get_plan("plan_1")["session"]["remaining_seconds"]
        self.advance(8)
        self.receiver.amount = 3
        self.ma.select("web-player", 0, 8)
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"]["position"], 3)
        self.assertEqual(after["session"]["remaining_seconds"], before-3)
        # A malformed future report cannot advance past this attempt's clock.
        self.receiver.amount = 100000
        self.advance(1)
        self.ma.select("web-player", 0, 9)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 9)

    async def test_next_item_and_eof_wait_for_rendered_audio(self):
        await self.start_observed(8)
        self.advance(3)
        self.receiver.amount = 9
        self.ma.select("web-player", 1, 1)
        await self.engine.tick()
        progress = self.engine.get_plan("plan_1")["progress"]
        self.assertEqual((progress["track_index"], progress["repeat_index"], progress["position"]), (0, 0, 8))
        self.receiver.amount = 11
        await self.engine.tick()
        progress = self.engine.get_plan("plan_1")["progress"]
        self.assertEqual((progress["track_index"], progress["repeat_index"], progress["position"]), (0, 1, 1))
        self.advance(30)
        self.receiver.amount = 15
        self.ma.select("web-player", 3, 10, state="idle", ended=True)
        await self.engine.tick()
        self.assertFalse(self.engine.get_plan("plan_1")["progress"]["completed"])
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["round_index"], 0)

    async def test_three_clips_twice_each_twice_rounds_preserve_sequence(self):
        self.ma.tracks = [{"uri": f"library://track/{i}", "name": name, "duration": 1}
                          for i, name in enumerate("ABC", 1)]
        await self.engine.command("plan_1", "play")
        for round_index in range(2):
            for index in range(6):
                self.advance(1)
                self.receiver.amount = float(index+1)
                if index < 5:
                    self.ma.select("web-player", index+1, 0)
                else:
                    self.ma.select("web-player", index, 1, state="idle", ended=True)
                await self.engine.tick()
            self.assertEqual(self.engine.get_plan("plan_1")["progress"]["round_index"], round_index+1)
        sequences = [args["media"] for command, args in self.ma.calls if command == "player_queues/play_media"]
        expected = [f"library://track/{i}" for i in (1, 1, 2, 2, 3, 3)]
        self.assertEqual(sequences, [expected, expected])
        self.assertTrue(self.engine.get_plan("plan_1")["progress"]["completed"])
        self.assertIsNone(self.receiver.permit)

    async def test_loss_freezes_checkpoint_before_any_queue_await(self):
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        self.ma.select("web-player", 0, 9)
        original = self.ma.queue

        async def observe_frozen(player_id):
            pending = self.store.get("engine:active")
            self.assertTrue(pending["managed_loss"])
            self.assertEqual(self.store.get("plan:plan_1")["session"]["status"], "paused")
            self.assertEqual(self.store.get("plan:plan_1")["progress"]["position"], 4)
            return await original(player_id)

        self.ma.queue = observe_frozen
        self.receiver.online = False
        result = await self.engine.managed_output_lost("web-player", "generation-1")
        self.assertEqual(result["status"], "paused")
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"], before["progress"])
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")

    async def test_offline_restart_never_checkpoints_stale_ma_time(self):
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        self.receiver.online = False
        self.ma.queues["web-player"]["available"] = False
        result = await self.engine.managed_output_lost("web-player", "generation-1")
        self.assertEqual(result["status"], "recovery_pending")
        self.advance(3600)
        self.engine = self.make_engine()
        self.ma.queues["web-player"].update(available=True, elapsed_time=9)
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"]["position"], 4)
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(after["playback_state"], "Paused")
        self.assertIsNone(self.store.get("engine:active"))
        self.receiver.generation, self.receiver.online = "generation-2", True
        await self.engine.tick()
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.ma.queues["web-player"]["elapsed_time"], 4)

    async def test_stale_generation_and_foreign_queue_are_not_paused(self):
        await self.start_observed()
        calls = len(self.ma.calls)
        ignored = await self.engine.managed_output_lost("web-player", "older-generation")
        self.assertEqual(ignored["status"], "ignored")
        self.assertEqual(len(self.ma.calls), calls)
        self.ma.queues["web-player"]["current_item"] = {"queue_item_id": "foreign"}
        self.receiver.online = False
        await self.engine.managed_output_lost("web-player", "generation-1")
        self.assertEqual(self.ma.queues["web-player"]["state"], "playing")
        self.assertFalse(any(command == "player_queues/pause" for command, _ in self.ma.calls[calls:]))

    async def test_ignored_pause_stays_recovery_pending(self):
        await self.start_observed()
        original = self.ma.call

        async def ignore_pause(command, args):
            if command != "player_queues/pause":
                return await original(command, args)

        self.ma.call = ignore_pause
        self.receiver.online = False
        with patch("listening.engine.asyncio.sleep", new=AsyncMock()):
            result = await self.engine.managed_output_lost("web-player", "generation-1")
        self.assertEqual(result["status"], "recovery_pending")
        self.assertIsNotNone(self.store.get("engine:active"))
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")

    async def test_skip_track_replaces_receiver_permit_and_keeps_actual_budget(self):
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        old = self.receiver.permit
        result = await self.engine.skip_track("plan_1", before["seek"]["track_token"])
        self.assertNotEqual(old, self.receiver.permit)
        self.assertEqual(result["progress"]["track_index"], 1)
        self.assertEqual(result["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(result["playback_state"], "Playing")

    async def test_live_seek_rebuilds_with_new_permit_without_billing_jump(self):
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        old_permit = self.receiver.permit
        result = await self.engine.seek("plan_1", 8, before["seek"]["track_token"])
        self.assertNotEqual(self.receiver.permit, old_permit)
        self.assertEqual(self.ma.queues["web-player"]["elapsed_time"], 8)
        self.assertEqual(result["session"]["id"], before["session"]["id"])
        self.assertEqual(result["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertFalse(any(command == "player_queues/seek" for command, _ in self.ma.calls))
        self.assertEqual(sum(command == "receiver/permit_ack" for command, _ in self.ma.calls), 2)

    async def test_disabled_schedule_does_not_prevent_manual_receiver_playback(self):
        self.assertFalse(self.engine.get_plan("plan_1")["config"]["enabled"])
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.ma.queues["web-player"]["state"], "playing")

    async def test_unchanged_saved_offline_receiver_allows_unrelated_edit(self):
        self.receiver.online = False
        result = await self.configure(name="Renamed plan")
        self.assertEqual(result["config"]["name"], "Renamed plan")
        config = self.engine.get_plan("plan_2")["config"]
        config["player_id"] = "web-player"
        with self.assertRaises(MAError):
            await self.engine.save_plan("plan_2", config=config)

    async def test_loss_during_queue_read_cannot_advance_late_observation(self):
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        original = self.ma.queue
        first = True

        async def drop_while_waiting(player_id):
            nonlocal first
            if first:
                first = False
                self.receiver.online = False
                self.advance(4)
                self.ma.select("web-player", 0, 9)
            return await original(player_id)

        self.ma.queue = drop_while_waiting
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"]["position"], before["progress"]["position"])
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(after["playback_state"], "Paused")

    async def test_ma_unavailable_freezes_even_with_fresh_browser_audio(self):
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        self.ma.queues["web-player"]["available"] = False
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["playback_state"], "Paused")
        self.assertEqual(after["progress"]["position"], before["progress"]["position"])
        self.assertIsNone(self.receiver.permit)
        self.assertTrue(self.store.get("engine:active")["managed_loss"])

    async def test_pause_snapshots_evidence_then_closes_gate_before_network(self):
        await self.start_observed()
        self.advance(2)
        self.receiver.amount = 5
        self.ma.select("web-player", 0, 6)
        original = self.ma.queue

        async def assert_gate_closed(player_id):
            self.assertIsNone(self.receiver.permit)
            return await original(player_id)

        self.ma.queue = assert_gate_closed
        after = await self.engine.command("plan_1", "pause")
        self.assertEqual(after["progress"]["position"], 5)
        self.assertEqual(after["session"]["remaining_seconds"], 1800-5)
        self.assertEqual(after["playback_state"], "Paused")

    async def test_failed_user_pause_is_paused_pending_not_playing_without_permit(self):
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        original = self.ma.call

        async def ignored_pause(command, args):
            if command != "player_queues/pause":
                return await original(command, args)

        self.ma.call = ignored_pause
        with patch("listening.engine.asyncio.sleep", new=AsyncMock()):
            with self.assertRaisesRegex(MAError, "not confirmed"):
                await self.engine.command("plan_1", "pause")
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["playback_state"], "Paused")
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertIsNotNone(self.store.get("engine:active"))
        self.assertIsNone(self.receiver.permit)

    async def test_transfer_away_revokes_receiver_and_old_loss_is_harmless(self):
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        config = before["config"]
        config["player_id"] = "zeppelin"
        after = await self.engine.save_plan("plan_1", config=config)
        self.assertEqual(after["config"]["player_id"], "zeppelin")
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(self.ma.queues["zeppelin"]["elapsed_time"], 4)
        self.assertIsNone(self.receiver.permit)
        self.receiver.online = False
        result = await self.engine.managed_output_lost("web-player", "generation-1")
        self.assertEqual(result["status"], "ignored")
        self.assertEqual(self.ma.queues["zeppelin"]["state"], "playing")

    async def test_hard_restart_keeps_last_durable_bookmark_without_loss_callback(self):
        await self.start_observed(6)
        before = self.engine.get_plan("plan_1")
        self.advance(100)
        self.ma.select("web-player", 0, 9)
        self.engine = self.make_engine()
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"]["position"], 6)
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(after["playback_state"], "Paused")

    async def test_shared_budget_uses_rendered_evidence_and_midnight_keeps_learning(self):
        await self.configure(manual_time_mode="shared")
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        self.assertEqual(before["daily"]["played_seconds"], 4)
        await self.engine.command("plan_1", "pause")
        self.advance(86400)
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"]["position"], 4)
        self.assertEqual(after["session"]["remaining_seconds"], 0)
        self.assertEqual(after["daily"]["played_seconds"], 0)

    async def test_stream_admission_requires_real_active_owned_queue(self):
        # A renderer prepared in isolation does not create a listening session.
        prepared = await self.receiver.prepare_start("web-player", "plan_1", "not-an-active-session", "attempt")
        self.assertFalse(await self.engine.managed_stream_authorized(
            "web-player", prepared["generation"], prepared["permit_id"]))
        await self.engine.command("plan_1", "play")
        permit = self.engine._active["managed_permit_id"]
        before = list(self.ma.calls)
        self.assertTrue(await self.engine.managed_stream_authorized("web-player", "generation-1", permit))
        self.assertEqual(self.ma.calls, before)
        self.ma.queues["web-player"]["current_item"] = {"queue_item_id": "foreign-controller-stream"}
        self.assertFalse(await self.engine.managed_stream_authorized("web-player", "generation-1", permit))
        self.assertEqual(self.ma.calls, before)

    async def test_stream_admission_rejects_stale_generation_permit_and_paused_session(self):
        await self.start_observed()
        old = self.receiver.permit
        self.assertFalse(await self.engine.managed_stream_authorized("web-player", "old-generation", old))
        self.assertFalse(await self.engine.managed_stream_authorized("web-player", "generation-1", "old-permit"))
        before = self.engine.get_plan("plan_1")
        await self.engine.seek("plan_1", 8, before["seek"]["track_token"])
        self.assertFalse(await self.engine.managed_stream_authorized("web-player", "generation-1", old))
        new = self.receiver.permit
        await self.engine.command("plan_1", "pause")
        self.assertFalse(await self.engine.managed_stream_authorized("web-player", "generation-1", new))

    async def test_stream_admission_rechecks_connection_after_ma_await(self):
        await self.engine.command("plan_1", "play")
        permit = self.receiver.permit
        original = self.ma.queue

        async def lose_during_read(player_id):
            result = await original(player_id)
            self.receiver.online = False
            return result

        self.ma.queue = lose_during_read
        self.assertFalse(await self.engine.managed_stream_authorized("web-player", "generation-1", permit))

    async def test_stream_admission_rejects_unknown_output_state_and_expired_date(self):
        await self.engine.command("plan_1", "play")
        permit = self.receiver.permit
        self.ma.queues["web-player"]["state"] = "unknown"
        self.assertFalse(await self.engine.managed_stream_authorized("web-player", "generation-1", permit))
        self.ma.queues["web-player"]["state"] = "playing"
        self.advance(86400)
        self.assertFalse(await self.engine.managed_stream_authorized("web-player", "generation-1", permit))

    async def test_stream_check_waiting_on_transfer_lock_does_not_deadlock_first_audio(self):
        await self.engine.command("plan_2", "play")
        original = self.ma.call
        checks = []

        async def request_stream_check(command, args):
            result = await original(command, args)
            if command == "player_queues/play_index" and args["queue_id"] == "web-player":
                checks.append(asyncio.create_task(self.engine.managed_stream_authorized(
                    "web-player", self.receiver.generation, self.receiver.permit)))
            return result

        self.ma.call = request_stream_check
        config = self.engine.get_plan("plan_2")["config"]
        config["player_id"] = "web-player"
        result = await asyncio.wait_for(self.engine.save_plan("plan_2", config=config), timeout=1)
        self.assertEqual(result["session_config"]["player_id"], "web-player")
        self.assertEqual(self.receiver.amount, 0)
        self.assertEqual(len(checks), 1)
        self.assertTrue(await asyncio.wait_for(checks[0], timeout=1))
        self.assertFalse(self.engine._command_observation("plan_2", "Playing")["playback_confirmed"])

    async def test_managed_eof_uses_render_tail_after_ma_has_already_gone_idle(self):
        self.ma.tracks = [{"uri": "library://track/1", "name": "Short clip", "duration": 1}]
        await self.configure(track_repeats=1, group_rounds=1)
        await self.engine.command("plan_1", "play")
        # Server is idle while delayed local output is still draining. This
        # idle_at must not make the later, fully rendered EOF look premature.
        self.advance(.6)
        self.receiver.amount = .2
        self.ma.select("web-player", 0, 1, state="idle", ended=False)
        await self.engine.tick()
        self.assertFalse(self.engine.get_plan("plan_1")["progress"]["completed"])
        self.advance(1)
        self.receiver.amount = 1
        self.ma.select("web-player", 0, 1, state="idle", ended=True)
        await self.engine.tick()
        self.assertTrue(self.engine.get_plan("plan_1")["progress"]["completed"])

    async def test_shutdown_retains_unconfirmed_managed_stop_without_cleanup_error(self):
        await self.start_observed()
        before = self.engine.get_plan("plan_1")
        original = self.ma.call

        async def ignored_pause(command, args):
            if command != "player_queues/pause":
                return await original(command, args)

        self.ma.call = ignored_pause
        with patch("listening.engine.asyncio.sleep", new=AsyncMock()):
            await self.engine.close()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["playback_state"], "Paused")
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertTrue(self.store.get("engine:active")["managed_loss"])
        self.assertIsNone(self.receiver.permit)

    async def test_drained_rounding_tail_completes_group_without_rounding_budget_credit(self):
        self.ma.tracks = [{"uri": f"library://track/{i}", "name": name, "duration": 10}
                          for i, name in enumerate("ABC", 1)]
        await self.configure(manual_time_mode="shared")
        await self.engine.command("plan_1", "play")
        self.advance(60.1)
        self.receiver.amount = 59.9719
        self.receiver.stream_drained = True
        self.ma.select("web-player", 5, 10, state="idle", ended=True)
        await self.engine.tick()
        result = self.engine.get_plan("plan_1")
        self.assertEqual(result["progress"]["round_index"], 1)
        self.assertFalse(result["progress"]["completed"])
        self.assertAlmostEqual(result["daily"]["played_seconds"], 59.9719)
        self.assertAlmostEqual(result["session"]["remaining_seconds"], 1800-59.9719)
        self.assertEqual(self.receiver.serial, 2)
        self.assertFalse(self.receiver.stream_drained)

    async def test_undrained_metadata_tail_cannot_complete_group(self):
        self.ma.tracks = [{"uri": "library://track/1", "name": "Clip", "duration": 60}]
        await self.configure(track_repeats=1)
        await self.engine.command("plan_1", "play")
        self.advance(61)
        self.receiver.amount = 59.9719
        self.ma.select("web-player", 0, 60, state="idle", ended=True)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["round_index"], 0)
        self.assertEqual(self.receiver.serial, 1)

    async def test_drained_missing_seconds_cannot_be_treated_as_metadata_rounding(self):
        self.ma.tracks = [{"uri": "library://track/1", "name": "Clip", "duration": 60}]
        await self.configure(track_repeats=1)
        await self.engine.command("plan_1", "play")
        self.advance(61)
        self.receiver.amount = 57
        self.receiver.stream_drained = True
        self.ma.select("web-player", 0, 60, state="idle", ended=True)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["round_index"], 0)
        self.assertEqual(self.receiver.serial, 1)

    async def test_drained_flag_never_relaxes_intermediate_occurrence_boundary(self):
        await self.engine.command("plan_1", "play")
        self.advance(11)
        self.receiver.amount = 9.98
        self.receiver.stream_drained = True
        self.ma.select("web-player", 1, 0)
        await self.engine.tick()
        progress = self.engine.get_plan("plan_1")["progress"]
        self.assertEqual((progress["track_index"], progress["repeat_index"]), (0, 0))
        self.assertEqual(self.engine._active["index"], 0)

    async def test_drained_flag_requires_ma_ended_not_just_final_item_position(self):
        self.ma.tracks = [{"uri": "library://track/1", "name": "Clip", "duration": 60}]
        await self.configure(track_repeats=1)
        await self.engine.command("plan_1", "play")
        self.advance(61)
        self.receiver.amount = 59.9719
        self.receiver.stream_drained = True
        self.ma.select("web-player", 0, 60, state="playing", ended=False)
        await self.engine.tick()
        result = self.engine.get_plan("plan_1")
        self.assertEqual(result["progress"]["round_index"], 0)
        self.assertAlmostEqual(result["progress"]["position"], 59.9719)
        self.assertAlmostEqual(result["session"]["remaining_seconds"], 1800-59.9719)

    async def test_empty_drained_renderer_cannot_complete_sub_tolerance_clip(self):
        self.ma.tracks = [{"uri": "library://track/1", "name": "Short word", "duration": .2}]
        await self.configure(track_repeats=1)
        await self.engine.command("plan_1", "play")
        self.advance(1)
        self.receiver.stream_drained = True
        self.ma.select("web-player", 0, .2, state="idle", ended=True)
        await self.engine.tick()
        result = self.engine.get_plan("plan_1")
        self.assertEqual(result["progress"]["round_index"], 0)
        self.assertFalse(result["progress"]["completed"])
        self.assertEqual(self.receiver.serial, 1)

    async def test_short_drained_clip_requires_99_percent_not_merely_positive_audio(self):
        self.ma.tracks = [{"uri": "library://track/1", "name": "Short word", "duration": .2}]
        await self.configure(track_repeats=1)
        await self.engine.command("plan_1", "play")
        self.advance(1)
        self.receiver.amount = .01
        self.receiver.stream_drained = True
        self.ma.select("web-player", 0, .2, state="idle", ended=True)
        await self.engine.tick()
        result = self.engine.get_plan("plan_1")
        self.assertEqual(result["progress"]["round_index"], 0)
        self.assertEqual(self.receiver.serial, 1)

    async def test_short_drained_clip_can_complete_with_sub_one_percent_metadata_tail(self):
        self.ma.tracks = [{"uri": "library://track/1", "name": "Short word", "duration": .2}]
        await self.configure(track_repeats=1, manual_time_mode="shared")
        await self.engine.command("plan_1", "play")
        self.advance(1)
        self.receiver.amount = .199
        self.receiver.stream_drained = True
        self.ma.select("web-player", 0, .2, state="idle", ended=True)
        await self.engine.tick()
        result = self.engine.get_plan("plan_1")
        self.assertEqual(result["progress"]["round_index"], 1)
        self.assertEqual(self.receiver.serial, 2)
        self.assertAlmostEqual(result["daily"]["played_seconds"], .199)
        self.assertAlmostEqual(result["session"]["remaining_seconds"], 1800-.199)
