"""Reordered queue clocks must not change the saved bookmark or consume a session."""
import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from listening.engine import Engine
from listening.store import Store
from test_engine import FakeMA, ListeningClock
from test_engine_logging import EventCapture


class PositionGuardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clock = ListeningClock(ZoneInfo("UTC"))
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.store = Store(Path(home) / "test.sqlite")
        self.addCleanup(self.store.close)
        self.ma = FakeMA()
        self.ma.playlists["library://playlist/1"] = [
            {"uri": "library://track/1", "name": "private-title", "duration": 725}]
        self.engine = self.make_engine()
        cfg = self.plan()["config"]
        cfg.update(playlist_uri="library://playlist/1", track_repeats=1, group_rounds=2)
        await self.engine.save_plan("plan_3", config=cfg)
        logger = logging.getLogger("listening.events")
        self.enterContext(patch.object(logger, "propagate", False))
        self.addCleanup(logger.setLevel, logger.level)
        logger.setLevel(logging.INFO)
        self.capture = EventCapture()
        logger.addHandler(self.capture)
        self.addCleanup(logger.removeHandler, self.capture)
        await self.engine.command("plan_3", "play")

    def make_engine(self):
        return Engine(self.store, self.ma, "private-player", now=lambda: self.clock.now,
                      monotonic=lambda: self.clock.mono)

    def plan(self):
        return self.engine.get_plan("plan_3")

    def reports(self):
        return [e for e in self.capture.events if e["event"] == "playback.position"]

    async def report(self, position, elapsed=1):
        self.clock.advance(elapsed)
        self.ma.select(0, elapsed=position)
        await self.engine.tick()
        return self.plan()["progress"]["position"]

    async def resume(self):
        await self.report(68.881, 68.881)
        await self.engine.command("plan_3", "pause")
        self.clock.advance(8.46)
        await self.engine.command("plan_3", "play")
        self.assertEqual(self.ma.current["elapsed_time"], 68)

    async def test_old_flow_after_resume_does_not_poison_progress_or_history(self):
        await self.resume()
        calls = len(self.ma.calls)
        before = self.plan()["session"]["remaining_seconds"]
        self.assertEqual(await self.report(709.272), 68)
        self.assertFalse(any(e["event"] == "track_resumed" for e in self.capture.events))
        for second in range(2, 116):
            self.assertEqual(await self.report(68 + second), 68 + second)
        self.assertAlmostEqual(before - self.plan()["session"]["remaining_seconds"], 115)
        self.assertEqual(len(self.ma.calls), calls)
        self.assertEqual([e["reason"] for e in self.reports()], ["ahead", "recovered"])
        self.assertEqual(self.reports()[0]["reported_seconds"], 709.272)
        self.assertNotIn("private-", str(self.reports()))
        await self.engine.command("plan_3", "pause")
        self.assertEqual(self.engine.listening_history()["days"][-1]["manual"], round(68.881 + 115))
        self.assertEqual(self.make_engine().get_plan("plan_3")["progress"]["position"], 183)

    async def test_pause_while_bad_samples_continue_keeps_bookmark(self):
        await self.resume()
        before = self.plan()["session"]["remaining_seconds"]
        for i in range(8):
            self.assertEqual(await self.report(709 + i), 68)
        self.assertEqual(len(self.reports()), 1)
        await self.engine.command("plan_3", "pause")
        saved = self.make_engine().get_plan("plan_3")
        self.assertEqual(saved["progress"]["position"], 68)
        self.assertEqual(saved["session"]["remaining_seconds"], before)

    async def test_round_start_and_mid_track_spike(self):
        self.clock.advance(725)
        self.ma.select(0, elapsed=0, state="idle", ended=True)
        await self.engine.tick()
        self.assertEqual(self.plan()["progress"]["round_index"], 1)
        before = self.plan()["session"]["remaining_seconds"]
        self.assertEqual(await self.report(58.263), 0)
        self.assertEqual(await self.report(2), 2)
        self.assertEqual(await self.report(94, 92), 94)
        self.assertEqual(await self.report(110), 94)
        self.assertEqual(await self.report(96), 96)
        self.assertEqual(await self.report(95.8), 96)
        self.assertEqual(await self.report(98), 98)
        self.assertAlmostEqual(before - self.plan()["session"]["remaining_seconds"], 98)

    async def test_stale_timestamp_and_real_stall_are_distinguishable(self):
        with patch("listening.engine.time.time", return_value=1100):
            self.ma.current["elapsed_time_last_updated"] = 1000
            self.assertEqual(await self.report(1), 0)
        self.assertEqual(self.reports()[0]["projected_seconds"], 101)
        self.assertEqual(self.reports()[0]["reported_at"], 1000)
        self.ma.current.pop("elapsed_time_last_updated")
        self.assertEqual(await self.report(2), 2)
        for _ in range(12):
            await self.report(2)
        self.assertEqual(await self.report(15), 15)
        self.assertEqual([e["reason"] for e in self.reports()],
                         ["ahead", "recovered", "stalled", "recovered"])

    async def test_declared_speed_logged_and_seek_can_escape_a_bad_clock(self):
        self.ma.current["playback_speed"] = 2.0
        await self.report(10, 5)
        self.assertEqual(self.reports()[0]["playback_speed"], 2)
        self.ma.current["playback_speed"] = 1.0
        self.assertEqual(await self.report(700), 10)
        before = self.plan()["session"]["remaining_seconds"]
        await self.engine.seek("plan_3", 644, self.plan()["seek"]["track_token"])
        await self.engine.tick()
        self.assertEqual(self.plan()["progress"]["position"], 644)
        self.assertEqual(self.plan()["session"]["remaining_seconds"], before)
        self.assertEqual(await self.report(645), 645)

    async def test_restart_does_not_restore_a_quarantined_position(self):
        await self.resume()
        await self.report(709, 6)
        self.engine = self.make_engine()
        await self.engine.tick()
        self.assertEqual(self.plan()["progress"]["position"], 68)

    async def test_small_repeated_jumps_cannot_accumulate_unbounded_lead(self):
        for i in range(1, 21):
            self.assertLessEqual(await self.report(2 * i), i + 3)
        self.assertEqual(self.reports()[-1]["reason"], "ahead")
        self.assertEqual(await self.report(21), 21)

    async def test_stale_time_on_reconnect_is_not_a_new_bookmark(self):
        await self.report(30, 30)
        self.ma.current["available"] = False
        await self.engine.tick()
        self.clock.advance(10)
        self.ma.current["available"] = True
        self.assertEqual(await self.report(641), 30)
        self.assertEqual(await self.report(31), 31)

    async def test_restart_before_first_poll_cannot_adopt_previous_flow(self):
        await self.resume()
        self.ma.select(0, elapsed=709.272)
        self.engine = self.make_engine()
        await self.engine.tick()
        self.assertLess(self.plan()["progress"]["position"], 69)
        self.assertEqual(self.reports()[-1]["reason"], "ahead")
