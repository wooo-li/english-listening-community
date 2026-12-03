import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

from listening.engine import Engine
from listening.ma import MAError, MusicAssistant
from listening.store import Store
from test_engine import FakeMA, ListeningClock


class PlanThreeAnnouncements(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "plan-three.sqlite")
        self.addCleanup(self.store.close)
        self.clock = ListeningClock(ZoneInfo("Asia/Singapore"))
        self.ma = FakeMA()
        self.engine = Engine(self.store, self.ma, "test-output", now=lambda: self.clock.now,
                             monotonic=lambda: self.clock.mono)
        self.plan = "plan_3"
        self.config = self.engine.get_plan(self.plan)["config"]
        self.config.update(playlist_uri="library://playlist/1", page_language="zh")
        self.config["days"]["mon"]["minutes"] = 1
        self.cues = []

        async def hear(player, language, cue):
            self.assertEqual(player, "test-output")
            self.assertIsNone(self.engine._active)
            self.cues.append((language, cue))
            self.clock.advance(5)

        self.ma.announce = hear
        await self.engine.save_plan(self.plan, config=self.config)

    async def test_daily_budget_excludes_both_clips_and_resume_is_silent(self):
        self.ma.playlists["library://playlist/1"][0]["duration"] = 120
        for command in ("play", "pause", "play"):
            await self.engine.command(self.plan, command)
        self.clock.advance(60)
        self.ma.select(0, elapsed=60)
        await self.engine.tick()
        await self.engine.tick()
        row = self.engine.get_plan(self.plan)
        self.assertEqual(row["progress"]["position"], 60)
        self.assertEqual(row["daily"]["listening_seconds"]["manual"], 60)
        self.assertEqual(self.cues, [("zh", "start"), ("zh", "end")])

    async def test_scheduled_final_round_announces_once_and_does_not_restart(self):
        self.engine.plan_management = True
        self.ma.playlists["library://playlist/1"] = self.ma.playlists["library://playlist/1"][:1]
        self.config.update(enabled=True, group_rounds=2, announcement_language="en")
        await self.engine.save_plan(self.plan, config=self.config)
        self.clock.now = self.clock.now.replace(hour=18, minute=0, second=0)
        await self.engine.tick()
        for _ in range(2):
            self.clock.advance(9)
            self.ma.select(0, elapsed=9)
            await self.engine.tick()
            self.clock.advance(1)
            self.ma.select(0, elapsed=0, state="idle", ended=True)
            await self.engine.tick()
        self.assertTrue(self.engine.get_plan(self.plan)["progress"]["completed"])
        self.assertEqual(self.engine.get_plan(self.plan)["daily"]["listening_seconds"]["scheduled"], 20)
        archived = self.store.get("plan:" + self.plan)
        self.assertEqual(archived["archived"]["reason"], "completed")
        self.clock.advance(86400)
        await self.engine.tick()
        self.assertEqual(self.store.get("plan:" + self.plan), archived)
        self.assertEqual(self.cues, [("en", "start"), ("en", "complete")])

    async def test_old_clients_preserve_disabled_switch_and_explicit_language(self):
        self.config.update(announcements=False, announcement_language="en")
        await self.engine.save_plan(self.plan, config=self.config)
        for key in ("announcements", "announcement_language", "page_language"):
            self.config.pop(key)
        self.config["name"] = "Updated name"
        await self.engine.save_plan(self.plan, config=self.config)
        self.assertEqual(self.engine.get_plan(self.plan)["config"]["announcement_language"], "en")
        await self.engine.command(self.plan, "play")
        await self.engine.command(self.plan, "pause")
        self.assertEqual(self.cues, [])

    async def test_missing_recordings_allow_content_to_start_and_finish_on_budget(self):
        self.ma.playlists["library://playlist/1"][0]["duration"] = 120
        with tempfile.TemporaryDirectory() as empty, patch("listening.engine.ANNOUNCEMENT_DIR", Path(empty)):
            await self.engine.command(self.plan, "play")
            self.assertEqual(self.ma.current["state"], "playing")
            self.clock.advance(60)
            self.ma.select(0, elapsed=60)
            await self.engine.tick()
            await self.engine.tick()
        state = self.engine.get_plan(self.plan)
        self.assertEqual(self.cues, [])
        self.assertIn(self.ma.current["state"], ("paused", "idle"))
        self.assertEqual(state["session"]["remaining_seconds"], 0)
        self.assertEqual(state["progress"]["position"], 60)
        self.assertEqual(state["daily"]["listening_seconds"]["manual"], 60)

    async def test_missing_completion_recording_still_archives_finished_plan(self):
        self.engine.plan_management = True
        self.ma.playlists["library://playlist/1"] = self.ma.playlists["library://playlist/1"][:1]
        with tempfile.TemporaryDirectory() as empty, patch("listening.engine.ANNOUNCEMENT_DIR", Path(empty)):
            await self.engine.command(self.plan, "play")
            self.clock.advance(9)
            self.ma.select(0, elapsed=9)
            await self.engine.tick()
            self.clock.advance(1)
            self.ma.select(0, elapsed=0, state="idle", ended=True)
            await self.engine.tick()
        self.assertEqual(self.cues, [])
        self.assertEqual(self.store.get("plan:" + self.plan)["archived"]["reason"], "completed")
        self.assertEqual(self.engine.get_plan(self.plan)["daily"]["listening_seconds"]["manual"], 10)

    async def test_failed_cue_does_not_replace_or_charge_content(self):
        self.ma.announce = AsyncMock(side_effect=MAError("cue unavailable"))
        await self.engine.command(self.plan, "play")
        self.assertEqual(self.ma.current["state"], "playing")
        self.assertEqual(self.engine.get_plan(self.plan)["session"]["remaining_seconds"], 60)
        self.assertEqual(len(self.ma.items), 2)

    async def test_ma_command_uses_selected_player_volume_and_fixed_asset(self):
        ma = MusicAssistant("http://ma", "test", None)
        ma.announcement_base_url = "http://listening:8098"
        ma.player = AsyncMock(return_value={"available": True, "volume_level": 19})
        ma.call = AsyncMock()
        await ma.announce("test-output", "zh", "complete")
        ma.call.assert_awaited_once_with("players/cmd/play_announcement", {
            "player_id": "test-output", "pre_announce": False, "volume_level": 19,
            "url": "http://listening:8098/static/announcements/zh-complete.mp3"})
        ma.player.return_value["volume_muted"] = True
        await ma.announce("test-output", "en", "end")
        self.assertEqual(ma.call.await_count, 1)

    async def test_end_cue_waits_for_both_queue_and_player_to_stop(self):
        ma = MusicAssistant("http://ma", "test", None)
        ma.announcement_base_url = "http://listening"
        ma.player = AsyncMock(side_effect=[
            {"playback_state": state} for state in ("playing", "paused", "playing", "idle")
        ])
        ma.queue = AsyncMock(side_effect=[{"state": state} for state in ("playing", "paused", "paused")])
        ma.call = AsyncMock()
        with patch("listening.ma.asyncio.sleep", new_callable=AsyncMock):
            await ma.announce("test-output", "zh", "end")
        self.assertEqual(ma.queue.await_count, 3)
        ma.call.assert_awaited_once_with("players/cmd/play_announcement", {
            "player_id": "test-output", "pre_announce": False,
            "url": "http://listening/static/announcements/zh-end.mp3"})

    async def test_end_cue_skipped_without_confirmation(self):
        ma = MusicAssistant("http://ma", "test", None)
        ma.announcement_base_url = "http://listening"
        ma.player = AsyncMock(return_value={"playback_state": "playing", "state": "paused"})
        ma.queue = AsyncMock(return_value={"state": "paused"})
        ma.call = AsyncMock()
        with patch("listening.ma._END_CUE_STOP_TIMEOUT", 0.01), self.assertRaises(TimeoutError):
            await ma.announce("test-output", "zh", "end")
        ma.call.assert_not_awaited()
