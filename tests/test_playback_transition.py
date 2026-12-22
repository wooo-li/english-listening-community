"""Exercise user controls against a delayed speaker, without waiting in real time."""
import asyncio
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

from listening.engine import Engine
from listening.playback import PlaybackError
from listening.store import Store
from test_engine import FakeMA, ListeningClock


class PlaybackTransitionTests(unittest.IsolatedAsyncioTestCase):
    plan = "plan_1"

    async def asyncSetUp(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "plans.sqlite"
        self.store = Store(path)
        self.addCleanup(self.store.close)
        self.reader = Store(path)
        self.addCleanup(self.reader.close)
        self.ma = FakeMA()
        self.ma.playlists["library://playlist/1"][0]["duration"] = 900
        self.ma.player = AsyncMock(return_value={"available": True, "playback_state": "playing"})
        self.clock = ListeningClock(ZoneInfo("UTC"))
        self.engine = Engine(self.store, self.ma, "speaker", now=lambda: self.clock.now,
                             monotonic=lambda: self.clock.mono)
        self.addAsyncCleanup(self.engine.close)
        config = self.view()["config"]
        config.update(enabled=True, playlist_uri="library://playlist/1")
        await self.engine.save_plan(self.plan, config=config)
        self.clock.now = self.clock.now.replace(hour=18, minute=0)
        await self.engine.tick()
        self.clock.advance(90)
        self.ma.select(0, elapsed=90)
        await self.engine.tick()
        self.assertEqual(self.view()["session"]["kind"], "scheduled")

    def view(self):
        return self.engine.get_plan(self.plan)

    async def tap(self, action):
        return await self.engine.control(self.plan, action)

    def count(self, action):
        return sum(name == "player_queues/" + action for name, _ in self.ma.calls)

    async def test_inflight_request_is_visible_and_not_queued_twice(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.engine.playback.pause

        async def delayed(player_id):
            entered.set()
            await release.wait()
            await original(player_id)

        self.engine.playback.pause = delayed
        task = asyncio.create_task(self.tap("pause"))
        try:
            await asyncio.wait_for(entered.wait(), 1)
            self.assertEqual(self.view()["playback_transition"]["action"], "pause")
            stale = await asyncio.wait_for(self.tap("play"), 1)
            self.assertEqual(stale["actions"], [])
        finally:
            release.set()
            await task
        self.assertEqual(self.count("pause"), 1)
        self.assertEqual(self.count("play_index"), 1)

    async def test_two_clients_cannot_reverse_or_double_charge_an_acknowledged_pause(self):
        first, second, stale = await asyncio.gather(self.tap("pause"), self.tap("play"), self.tap("pause"))
        for result in (first, second, stale):
            self.assertEqual(result["playback_transition"], {"action": "pause", "phase": "pending"})
            self.assertEqual(result["actions"], [])
            self.assertFalse(result["seek"]["available"])
        self.assertEqual(self.count("pause"), 1)
        self.assertEqual(self.count("play_index"), 1)
        saved = self.reader.get("plan:" + self.plan)
        self.assertEqual(saved["progress"]["position"], 90)
        self.assertEqual(saved["daily"]["played_seconds"], 90)
        self.assertNotIn("playback_transition", saved)
        history = self.reader.listening_totals("2026-11-09", "2026-11-09")
        self.clock.advance(3)
        await self.engine.tick()
        self.assertEqual(self.view()["actions"], [])  # Queue is idle but the player isn't.
        self.ma.player.return_value.update(playback_state="paused")
        await self.engine.tick()
        self.assertNotIn("playback_transition", self.view())
        self.assertIn("play", self.view()["actions"])
        self.assertEqual(self.reader.get("plan:" + self.plan)["daily"], saved["daily"])
        self.assertEqual(self.reader.listening_totals("2026-11-09", "2026-11-09"), history)

    async def test_minimum_feedback_both_directions_and_resume_needs_owned_playback(self):
        self.ma.player.return_value = {"available": True, "state": "idle"}
        await self.tap("pause")
        await self.engine.tick()
        self.clock.advance(1.99)
        self.assertEqual((await self.tap("play"))["actions"], [])
        self.clock.advance(.02)
        resumed = await self.tap("play")
        self.assertEqual(resumed["playback_transition"]["action"], "play")
        await self.tap("pause")
        await self.tap("play")
        self.assertEqual(self.count("pause"), 1)
        self.assertEqual(self.count("play_index"), 2)
        self.ma.current["state"] = "buffering"
        self.clock.advance(2)
        await self.engine.tick()
        self.assertEqual(self.view()["actions"], [])
        self.clock.advance(3)
        self.assertEqual(self.view()["playback_transition"]["phase"], "unconfirmed")
        await self.tap("play")  # Re-check, never rebuild a live queue.
        self.assertEqual(self.count("play_index"), 2)
        self.ma.current["state"] = "playing"
        self.ma.player.return_value.update(state="playing")
        self.clock.advance(1)
        await self.engine.tick()
        self.assertEqual(self.view()["actions"], [])
        self.clock.advance(1)
        self.assertIn("pause", self.view()["actions"])
        self.assertNotIn("playback_transition", self.view())

    async def test_timeout_and_retry_only_pause_the_original_owned_queue(self):
        await self.tap("pause")
        self.ma.current.update(state="playing", elapsed_time=560)
        self.clock.advance(5)
        result = await self.tap("play")
        self.assertEqual(result["actions"], ["pause"])
        self.assertEqual(result["playback_transition"]["phase"], "unconfirmed")
        self.assertEqual(self.count("play_index"), 1)
        await asyncio.gather(self.tap("pause"), self.tap("pause"))
        self.assertEqual(self.count("pause"), 2)
        self.assertEqual(self.view()["progress"]["position"], 90)
        self.assertEqual(self.view()["daily"]["played_seconds"], 90)
        self.clock.advance(5)
        self.ma.current.update(state="playing", current_item={"queue_item_id": "other"})
        await self.tap("pause")
        self.assertEqual(self.count("pause"), 2)
        self.assertEqual(self.count("play_index"), 1)

    async def test_unavailable_read_never_confirms_or_stops_the_scheduler(self):
        await self.tap("pause")
        self.ma.player.side_effect = PlaybackError("disconnected")
        self.clock.advance(2)
        await self.engine.tick()
        self.assertEqual(self.view()["actions"], [])
        self.ma.player.side_effect = None
        self.ma.player.return_value = {"available": False, "state": "idle"}
        self.clock.advance(2)
        await self.engine.tick()
        self.clock.advance(1)
        self.assertEqual(self.view()["actions"], ["pause"])
        self.ma.player.return_value.update(available=True)
        await self.tap("pause")
        self.assertEqual(self.count("pause"), 1)
        await self.engine.tick()
        self.clock.advance(2)
        self.assertIn("play", self.view()["actions"])
