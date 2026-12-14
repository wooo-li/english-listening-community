"""Playback boundary contracts using local fakes only."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, call

from listening.engine import Engine
from listening.ma import MAError
from listening.ma_playback import MusicAssistantPlayback
from listening.playback import Playback
from listening.store import Store
from test_engine import FakeMA, TRACKS


class PlaybackTests(unittest.IsolatedAsyncioTestCase):
    async def test_prepare_verifies_duplicate_occurrences_without_starting(self):
        client = FakeMA()
        audio = MusicAssistantPlayback(client)
        ids = await audio.prepare("room", ["library://track/1"] * 2)
        self.assertEqual(len(set(ids)), 2)
        self.assertEqual([command for command, _ in client.calls], [
            "player_queues/clear", "player_queues/repeat", "player_queues/shuffle",
            "player_queues/autoplay", "player_queues/crossfade", "player_queues/play_media"])
        await audio.start("room", 4)
        sample = await audio.queue("room")
        self.assertEqual(sample["item_id"], ids[0])
        self.assertEqual(sample["elapsed_time"], 4)
        self.assertNotIn("current_item", sample)

    async def test_unverified_queue_never_starts(self):
        client = FakeMA()
        client.queue_items = AsyncMock(return_value=[{"media_item": {"uri": "library://track/2"}}])
        with self.assertRaisesRegex(MAError, "requested listening sequence"):
            await MusicAssistantPlayback(client).prepare("room", ["library://track/1"])
        self.assertNotIn("player_queues/play_index", [command for command, _ in client.calls])

    async def test_engine_uses_injected_playback_and_leaves_foreign_queue_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "plan.sqlite")
            try:
                audio = AsyncMock(spec=Playback)
                audio.queue.return_value = {"available": True, "state": "idle"}
                audio.player.return_value = {"available": True}
                audio.playlist_tracks.return_value = TRACKS
                audio.prepare.return_value = ["ours-1", "ours-2"]
                engine = Engine(store, None, "room", playback=audio)
                settings = engine.get_plan("plan_3")["config"]
                settings["playlist_uri"] = "library://playlist/1"
                await engine.save_plan("plan_3", config=settings)
                await engine.command("plan_3", "play")
                actions = [c for c in audio.mock_calls if c[0] in ("prepare", "announce", "start")]
                self.assertEqual(actions, [call.prepare("room", [t["uri"] for t in TRACKS]),
                                           call.announce("room", "en", "start"), call.start("room", 0)])
                audio.queue.return_value = {"available": True, "state": "playing", "item_id": "foreign"}
                await engine.command("plan_3", "pause")
                audio.pause.assert_not_awaited()
            finally:
                store.close()
