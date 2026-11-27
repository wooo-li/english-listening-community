"""Deterministic PoC lifecycle checks; temporary state and fake MA only."""

import copy
from datetime import datetime, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from listening.engine import Engine
from listening.store import Store
from test_output_engine import MultiPlayerMA
from lifecycle import ReceiverLifecycleGuard, ReceiverRecoveryPending


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="receiver-lifecycle-test-")
        self.store = Store(Path(self.temp.name) / "state.sqlite3")
        self.ma = MultiPlayerMA()
        self.now = datetime(2026, 11, 11, 18, 0, tzinfo=ZoneInfo("Asia/Singapore"))
        self.mono = 100.0
        self.engine = self.make_engine()
        self.guard = ReceiverLifecycleGuard(self.engine)
        config = self.engine.get_plan("plan_1")["config"]
        config.update(playlist_uri="library://playlist/1", player_id="web-player",
                      enabled=False, track_repeats=2, group_rounds=2,
                      manual_time_mode="separate")
        await self.engine.save_plan("plan_1", config=config)

    def make_engine(self):
        return Engine(self.store, self.ma, "web-player", "Asia/Singapore",
                      now=lambda: self.now, monotonic=lambda: self.mono)

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)
        self.mono += seconds

    async def start(self):
        generation = await self.guard.admit("receiver-a", "web-player")
        await self.engine.command("plan_1", "play")
        self.advance(4)
        self.ma.select("web-player", 0, 4)
        await self.engine.tick()
        self.assertTrue(self.guard.rendering_allowed("receiver-a", generation))
        return generation

    async def test_admission_does_not_save_or_start(self):
        before = self.engine.get_plan("plan_1")
        calls = len(self.ma.calls)
        generation = await self.guard.admit("receiver-a", "web-player")
        self.assertTrue(self.guard.is_admitted("receiver-a", generation))
        self.assertFalse(self.guard.rendering_allowed("receiver-a", generation))
        self.assertEqual(self.engine.get_plan("plan_1"), before)
        self.assertEqual(len(self.ma.calls), calls)

    async def test_close_freezes_then_reopen_requires_explicit_resume(self):
        generation = await self.start()
        before = self.engine.get_plan("plan_1")
        result = await self.guard.disconnect("receiver-a", generation)
        self.assertEqual(result["status"], "paused")
        self.assertFalse(self.guard.is_admitted("receiver-a", generation))
        self.assertFalse(self.guard.rendering_allowed("receiver-a", generation))
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")
        self.advance(3600)
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"]["position"], before["progress"]["position"])
        self.assertEqual(after["session"]["id"], before["session"]["id"])
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(after["daily"]["played_seconds"], 0)
        calls = len(self.ma.calls)
        reopened = await self.guard.admit("receiver-a", "web-player")
        self.assertNotEqual(reopened, generation)
        self.assertFalse(self.guard.rendering_allowed("receiver-a", reopened))
        self.assertEqual(len(self.ma.calls), calls)
        await self.engine.command("plan_1", "play")
        self.assertTrue(self.guard.rendering_allowed("receiver-a", reopened))
        resumed = self.engine.get_plan("plan_1")
        self.assertEqual(resumed["session"]["id"], before["session"]["id"])
        self.assertEqual(resumed["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(self.ma.queues["web-player"]["elapsed_time"], 4)

    async def test_offline_loss_is_durable_and_stale_queue_time_is_not_billed(self):
        generation = await self.start()
        before = self.engine.get_plan("plan_1")
        self.ma.queues["web-player"]["available"] = False
        result = await self.guard.disconnect("receiver-a", generation)
        self.assertEqual(result["status"], "recovery_pending")
        self.assertIsNotNone(self.store.get("engine:active")["receiver_loss"])
        self.advance(180)
        self.ma.queues["web-player"]["elapsed_time"] = 9
        await self.engine.tick()
        with self.assertRaises(ReceiverRecoveryPending):
            await self.guard.admit("receiver-a", "web-player")
        self.ma.queues["web-player"]["available"] = True
        reopened = await self.guard.admit("receiver-a", "web-player")
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")
        self.assertFalse(self.guard.rendering_allowed("receiver-a", reopened))
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"]["position"], 4)
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertIsNone(self.engine._pending_recovery)
        self.assertIsNone(self.store.get("engine:active"))

    async def test_ignored_pause_cannot_admit_or_report_confirmed_pause(self):
        generation = await self.start()
        original = self.ma.call

        async def ignore_pause(command, args):
            if command != "player_queues/pause":
                return await original(command, args)

        self.ma.call = ignore_pause
        with patch("listening.engine.asyncio.sleep", new=AsyncMock()):
            result = await self.guard.disconnect("receiver-a", generation)
            self.assertEqual(result["status"], "recovery_pending")
            with self.assertRaises(ReceiverRecoveryPending):
                await self.guard.admit("receiver-a", "web-player")
        self.assertIsNotNone(self.engine._pending_recovery)
        self.assertFalse(self.guard.rendering_allowed("receiver-a", generation))

    async def test_old_generation_disconnect_cannot_pause_reopened_session(self):
        generation = await self.start()
        await self.guard.disconnect("receiver-a", generation)
        reopened = await self.guard.admit("receiver-a", "web-player")
        await self.engine.command("plan_1", "play")
        self.assertTrue(self.guard.rendering_allowed("receiver-a", reopened))
        calls = len(self.ma.calls)
        result = await self.guard.disconnect("receiver-a", generation)
        self.assertEqual(result, {"status": "ignored", "reason": "stale_generation"})
        self.assertEqual(len(self.ma.calls), calls)
        self.assertTrue(self.guard.rendering_allowed("receiver-a", reopened))

    async def test_output_transfer_makes_old_disconnect_harmless(self):
        generation = await self.start()
        config = self.engine.get_plan("plan_1")["config"]
        config["player_id"] = "zeppelin"
        await self.engine.save_plan("plan_1", config=config)
        calls = len(self.ma.calls)
        result = await self.guard.disconnect("receiver-a", generation)
        self.assertEqual(result["reason"], "session_or_output_changed")
        self.assertEqual(len(self.ma.calls), calls)
        self.assertEqual(self.engine._active["player_id"], "zeppelin")
        self.assertEqual(self.ma.queues["zeppelin"]["state"], "playing")

    async def test_replaced_session_is_not_paused_by_old_callback(self):
        generation = await self.start()
        await self.engine.command("plan_1", "pause")
        state = self.engine._state("plan_1")
        state["session"]["status"] = "ended"
        state["session"]["remaining_seconds"] = 0
        await self.engine.command("plan_1", "play")
        session_id = self.engine.get_plan("plan_1")["session"]["id"]
        calls = len(self.ma.calls)
        result = await self.guard.disconnect("receiver-a", generation)
        self.assertEqual(result["reason"], "session_or_output_changed")
        self.assertEqual(len(self.ma.calls), calls)
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["id"], session_id)
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["status"], "playing")

    async def test_foreign_queue_is_not_paused(self):
        generation = await self.start()
        self.ma.queues["web-player"]["current_item"] = {"queue_item_id": "not-owned"}
        calls = len(self.ma.calls)
        result = await self.guard.disconnect("receiver-a", generation)
        self.assertEqual(result["status"], "paused")
        self.assertTrue(result["foreign_queue"])
        self.assertEqual(len(self.ma.calls), calls)
        self.assertEqual(self.ma.queues["web-player"]["state"], "playing")
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 4)

    async def test_poc_restart_retains_recovery_and_never_admits_stale_audio(self):
        generation = await self.start()
        self.ma.queues["web-player"]["available"] = False
        await self.guard.disconnect("receiver-a", generation)
        self.advance(60)
        self.engine = self.make_engine()
        self.guard = ReceiverLifecycleGuard(self.engine)
        with self.assertRaises(ReceiverRecoveryPending):
            await self.guard.admit("receiver-a", "web-player")
        self.ma.queues["web-player"].update(available=True, elapsed_time=8)
        reopened = await self.guard.admit("receiver-a", "web-player")
        self.assertFalse(self.guard.rendering_allowed("receiver-a", reopened))
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 4)
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1796)

    async def test_duplicate_admission_fences_old_audio_before_returning(self):
        generation = await self.start()
        reopened = await self.guard.admit("receiver-a", "web-player")
        self.assertNotEqual(reopened, generation)
        self.assertFalse(self.guard.rendering_allowed("receiver-a", generation))
        self.assertFalse(self.guard.rendering_allowed("receiver-a", reopened))
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")

    async def test_normal_engine_recovery_cannot_advance_a_lost_receiver_cursor(self):
        generation = await self.start()
        self.ma.queues["web-player"]["available"] = False
        await self.guard.disconnect("receiver-a", generation)
        self.advance(100)
        self.ma.queues["web-player"].update(available=True, elapsed_time=9)
        with patch("listening.engine.asyncio.sleep", new=AsyncMock()):
            await self.engine.tick()
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["progress"]["position"], 4)
        self.assertEqual(state["session"]["remaining_seconds"], 1796)
        self.assertIsNotNone(self.engine._pending_recovery)

    async def test_audio_suspension_freezes_even_if_queue_clock_keeps_advancing(self):
        generation = await self.start()
        before = self.engine.get_plan("plan_1")
        # Renderer sends statechange immediately. Even if MA reports later
        # progress, detected suspension must retain the last trusted checkpoint.
        self.ma.queues["web-player"]["elapsed_time"] = 6
        result = await self.guard.lost_audio("receiver-a", generation)
        self.assertEqual(result["status"], "paused")
        self.advance(90)
        self.ma.queues["web-player"].update(elapsed_time=9, state="playing")
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertFalse(self.guard.rendering_allowed("receiver-a", generation))
        self.assertEqual(after["progress"]["position"], 4)
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(after["daily"]["played_seconds"], 0)


if __name__ == "__main__":
    unittest.main()
