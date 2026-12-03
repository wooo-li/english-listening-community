"""Real registry/engine handshake interoperability with fake MA/audio only."""

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from zoneinfo import ZoneInfo

from listening.engine import Engine
from listening.receivers import ReceiverRegistry, _Connection, MAPPING_PREFIX
from listening.store import Store
from test_output_engine import MultiPlayerMA


class ReceiverEngineIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name)/"state.sqlite")
        self.ma = MultiPlayerMA()
        self.now = datetime(2026, 11, 9, 17, 0, tzinfo=ZoneInfo("Asia/Singapore"))
        self.mono = 100.0
        self.ref, self.generation = "a"*32, "connection-generation"
        self.store.set(MAPPING_PREFIX+self.ref, {"receiver_id": "web-player", "player_id": "web-player",
            "verified": True, "name": "Fixture receiver"})
        auth = SimpleNamespace(session_identity=lambda session_key, **kwargs: {"username": "family"})
        self.engine = Engine(self.store, self.ma, "web-player", "Asia/Singapore",
            now=lambda: self.now, monotonic=lambda: self.mono)
        self.registry = ReceiverRegistry(self.store, self.ma, self.engine, auth, monotonic=lambda: self.mono)
        self.engine.managed_outputs = self.registry
        self.frames = []
        self.ws = SimpleNamespace(closed=False, send_json=self.browser_receive, close=self.browser_close)
        self.connection = _Connection(self.ref, "web-player", self.generation, "marker", "session",
            self.ws, self.mono, player_id="web-player", verified=True, audio_running=True)
        self.registry.connections[self.ref] = self.connection
        self.stream = 0
        original = self.ma.call

        async def protocol_start(command, args):
            result = await original(command, args)
            if command == "player_queues/play_index" and args["queue_id"] == "web-player":
                self.stream += 1
                # The protocol stream starts while the play command holds the
                # engine lock. Registry must schedule, never await it in relay.
                await self.control("stream_check", permit_id=self.connection.permit["permit_id"],
                                   stream_id=self.stream)
            return result

        self.ma.call = protocol_start
        for plan_id, player_id in (("plan_1", "web-player"), ("plan_2", "zeppelin")):
            config = self.engine.get_plan(plan_id)["config"]
            config.update(player_id=player_id, playlist_uri="library://playlist/1", track_repeats=2, group_rounds=2)
            await self.engine.save_plan(plan_id, config=config)

    async def asyncTearDown(self):
        await self.registry.close()
        self.store.close()
        self.temp.cleanup()

    async def browser_close(self, **kwargs):
        self.ws.closed = True

    async def browser_receive(self, frame):
        self.frames.append(frame)
        if frame["$receiver"] == "announcement":
            await self.control("announcement_done", cue_id=frame["cue_id"], ok=True)
        if frame["$receiver"] == "prepare":
            await self.control("prepared", permit_id=frame["permit_id"])

    async def control(self, kind, **fields):
        await self.registry._control(self.connection, {
            "$receiver": kind, "generation": self.generation, **fields})

    async def stream_result(self):
        task = self.connection.stream_check_task
        if task:
            await asyncio.wait_for(asyncio.shield(task), timeout=1)
        results = [frame for frame in self.frames if frame["$receiver"] == "stream_allowed"]
        self.assertTrue(results)
        return results[-1]

    async def advance_rendered(self, seconds, elapsed):
        self.now += timedelta(seconds=seconds)
        self.mono += seconds
        await self.control("telemetry", audio_state="running",
            permit_id=self.connection.permit["permit_id"], rendered_seconds=elapsed)
        self.ma.select("web-player", 0, elapsed)
        await self.engine.tick()

    async def test_prepare_start_stream_authorization_telemetry_and_loss_interoperate(self):
        await asyncio.wait_for(self.engine.command("plan_1", "play"), timeout=1)
        authorized = await self.stream_result()
        self.assertTrue(authorized["allowed"])
        self.assertEqual(authorized["stream_id"], 1)
        await self.advance_rendered(4, 4)
        before = self.engine.get_plan("plan_1")
        self.assertEqual(before["progress"]["position"], 4)
        self.assertEqual(before["session"]["remaining_seconds"], 1800-4)
        await self.control("disconnect")
        tasks = list(self.registry._tasks)
        if tasks:
            await asyncio.wait_for(asyncio.gather(*tasks), timeout=1)
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["playback_state"], "Paused")
        self.assertEqual(after["progress"]["position"], 4)
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(self.ma.queues["web-player"]["state"], "idle")

    async def test_transfer_returns_before_first_stream_check_without_circular_lock(self):
        await self.engine.command("plan_2", "play")
        config = self.engine.get_plan("plan_2")["config"]
        config["player_id"] = "web-player"
        result = await asyncio.wait_for(self.engine.save_plan("plan_2", config=config), timeout=1)
        self.assertEqual(result["session_config"]["player_id"], "web-player")
        self.assertTrue((await self.stream_result())["allowed"])
        self.assertEqual(self.registry.rendered_seconds("web-player", self.generation,
            self.connection.permit["permit_id"]), 0)
        self.assertEqual(result["session"]["remaining_seconds"], 1800)

    async def test_foreign_replacement_stream_is_rejected_before_audio_credit(self):
        await self.engine.command("plan_1", "play")
        self.assertTrue((await self.stream_result())["allowed"])
        await self.advance_rendered(4, 4)
        before = self.engine.get_plan("plan_1")
        self.ma.queues["web-player"]["current_item"] = {"queue_item_id": "foreign-stream"}
        permit = self.connection.permit["permit_id"]
        await self.control("stream_check", permit_id=permit, stream_id=2)
        self.assertFalse((await self.stream_result())["allowed"])
        self.assertIsNone(self.connection.permit)
        self.assertTrue(any(frame["$receiver"] == "revoke" for frame in self.frames))
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["progress"]["position"], before["progress"]["position"])
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])

    async def test_real_registry_drained_evidence_allows_only_rounded_terminal_tail(self):
        self.ma.tracks = [{"uri": f"library://track/{i}", "name": name, "duration": 10}
                          for i, name in enumerate("ABC", 1)]
        config = self.engine.get_plan("plan_1")["config"]
        config["manual_time_mode"] = "shared"
        await self.engine.save_plan("plan_1", config=config)
        await self.engine.command("plan_1", "play")
        self.assertTrue((await self.stream_result())["allowed"])
        self.now += timedelta(seconds=60.1)
        self.mono += 60.1
        permit = self.connection.permit["permit_id"]
        await self.control("telemetry", audio_state="running", permit_id=permit,
                           rendered_seconds=59.9719, stream_drained=True)
        self.assertTrue(self.registry.drained("web-player", self.generation, permit))
        self.ma.select("web-player", 5, 10, state="idle", ended=True)
        await self.engine.tick()
        result = self.engine.get_plan("plan_1")
        self.assertEqual(result["progress"]["round_index"], 1)
        self.assertAlmostEqual(result["daily"]["played_seconds"], 59.9719)
        self.assertAlmostEqual(result["session"]["remaining_seconds"], 1800-59.9719)
        self.assertTrue((await self.stream_result())["allowed"])
        self.assertFalse(self.registry.drained("web-player", self.generation, permit))
