"""Offline MA 2.10.9 queue smoke test. Run only in a disposable container.

The builtin provider, queue ingestion and PCM decoder are real. The output,
player controls and clock are simulated. No device or account is required.
"""

import asyncio
import logging
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

from aiohttp import web
from music_assistant.controllers.streams.audio_buffer import AudioBuffer
from music_assistant.mass import MusicAssistant
from music_assistant_models.enums import (
    ContentType,
    MediaType,
    QueueOption,
    VolumeNormalizationMode,
)
from music_assistant_models.media_items import AudioFormat
from test_engine import FakeMA
from zeroconf import IPVersion
from zeroconf.asyncio import AsyncZeroconf

from cuckoocue.audio_engine.mp3 import RATE
from listening.audio_stream import PREFIX
from listening.engine import ANNOUNCEMENT_DIR, Engine
from listening.store import Store
from listening.virtual_audio import VirtualAudio


class SilentOutput(FakeMA):
    def __init__(self, m):
        super().__init__()
        self.m = m
        self.playlists["library://playlist/1"] = [
            {"uri": "library://track/" + k, "name": k, "duration": 20} for k in ("ana", "emma")
        ]
        self.q = m.player_queues
        self.sink = MagicMock()
        self.sink.extra_data = {}
        self.sink.player_id = "silent"
        self.sink.available = True
        self.sink.active_source = None
        self.sink.state.name = "silent"
        self.sink.state.available = True
        self.sink.state.active_source = "silent"
        m.players.get_player = lambda *a, **kw: self.sink

    async def call(self, cmd, args=None):
        await super().call(cmd, args)
        if cmd == "player_queues/clear":
            g = self.q.on_player_register.__func__.__globals__
            self.q._queue_data["silent"] = g["PlayerQueueData"](
                queue=g["PlayerQueue"](
                    queue_id="silent", active=False, display_name="silent", available=True, items=0
                )
            )
        if cmd == "player_queues/play_media":
            await self.q.play_media("silent", args["media"], option=QueueOption.ADD, shuffle=False)
            items = self.q._queue_data["silent"].items
            assert len(items) == 1
            self.loaded = items[0]
            self.items = [self.loaded.to_dict()]
            self.current["current_item"] = self.items[0]
            assert items[0].media_item.uri == args["media"][0]
            print(
                "QUEUE",
                len(items),
                items[0].duration,
                items[0].media_item.uri == args["media"][0],
                flush=True,
            )

    async def decode(self, route):
        item = self.loaded
        provider = self.m.get_provider("builtin")
        sd = item.streamdetails = await provider.get_stream_details(item.media_item.item_id, MediaType.TRACK)
        sd.duration = item.duration
        sd.volume_normalization_mode = VolumeNormalizationMode.DISABLED
        buf = await AudioBuffer.get_buffer(self.m, sd, seek_position_ms=0, wait_ready=True, reason="prepare")
        fmt = AudioFormat(content_type=ContentType.PCM_S16LE, sample_rate=RATE, bit_depth=16, channels=2)
        stream = self.m.streams.audio.get_queue_item_stream(
            item,
            fmt,
            seek_position=0,
            prepared_buffer=buf,
            normalization_override=VolumeNormalizationMode.DISABLED,
            exact_seek=True,
        )
        try:
            got = b"".join([block async for block in stream])
        finally:
            await stream.aclose()
            await buf.clear()
        ref = await asyncio.to_thread(
            lambda: b"".join(route.renderer.chunks(route.timeline, route.offset, route.timeline.frames))
        )
        print("OUTPUT", len(got) // 4, len(ref) // 4, got == ref, flush=True)
        assert got == ref


async def main(root):
    # Synthetic repeated speech, generated only as input fixtures in tmpfs.
    for name, cue in (("ana", "en-start"), ("emma", "zh-start")):
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-stream_loop",
                "-1",
                "-i",
                str(ANNOUNCEMENT_DIR / (cue + ".mp3")),
                "-t",
                "20",
                "-codec:a",
                "libmp3lame",
                "-q:a",
                "4",
                str(root / (name + ".mp3")),
            ],
            check=True,
        )
    for d in ("ma", "cache"):
        (root / d).mkdir()
    m = MusicAssistant(str(root / "ma"), str(root / "cache"), safe_mode=True)
    logging.disable(logging.CRITICAL)
    try:
        await asyncio.wait_for(m.start(), 30)
        print("MA ready", flush=True)
        transport = SilentOutput(m)
        store = Store(root / "test.sqlite")
        start = datetime(2026, 12, 30, 18, tzinfo=UTC)
        t = 0
        engine = Engine(
            store, transport, "silent", now=lambda: start + timedelta(seconds=t), monotonic=lambda: t
        )
        app = web.Application()
        audio = engine.audio = VirtualAudio(
            lambda uri: root / (uri.split("/")[-1] + ".mp3"), lambda: origin, ANNOUNCEMENT_DIR
        )
        app.router.add_get(PREFIX + "{token}.wav", audio.streams.serve)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        origin = f"http://127.0.0.1:{runner.addresses[0][1]}"

        async def tick(seconds, pos, ended=False):
            nonlocal t
            t += seconds
            transport.select(0, pos, "idle" if ended else "playing", ended)
            await engine.tick()

        for plan, language in [("plan_1", "en"), ("plan_2", "zh")]:
            state = engine._state(plan)
            state["config"].update(
                playlist_uri="library://playlist/1",
                track_repeats=1,
                group_rounds=1,
                announcements=True,
                announcement_language=language,
                manual_time_mode="shared",
            )
            state["daily"].update(initialized=True, target_seconds=60, played_seconds=40)
            await engine.command(plan, "play")
            stream = audio.streams.current
            await transport.decode(stream)
            assert audio.run.model.heard == 0
            intro = stream.timeline.body_start / RATE
            await tick(intro + 4, intro + 4)
            await engine.command(plan, "pause")
            t += 10
            await engine.command(plan, "play")
            await transport.decode(audio.streams.current)
            await tick(1, 1)
            await engine.seek(plan, 8, engine.get_plan(plan)["seek"]["track_token"])
            await transport.decode(audio.streams.current)
            await tick(1, 1)
            await engine.skip_track(plan, engine.get_plan(plan)["seek"]["track_token"])
            stream = audio.streams.current
            await transport.decode(stream)
            assert stream.timeline.body_end == 14 * RATE
            await tick(14, 14)
            assert engine.get_plan(plan)["audio_phase"] == "outro"
            await tick(stream.timeline.frames / RATE - 14 + 0.01, stream.timeline.frames / RATE, True)
            view = engine.get_plan(plan)
            print(
                "END",
                language,
                view["daily"]["listening_seconds"]["manual"],
                view["progress"]["position"],
                view["playback_state"],
                flush=True,
            )
            assert view["daily"]["listening_seconds"]["manual"] == 20 and view["progress"]["position"] == 11
            assert engine._active is None
        await runner.cleanup()
        store.close()
    finally:
        await m.stop()


if __name__ == "__main__":

    def local_discovery(**kwargs):
        return AsyncZeroconf(interfaces=["127.0.0.1"], ip_version=IPVersion.V4Only)

    with (
        tempfile.TemporaryDirectory() as folder,
        patch("music_assistant.controllers.discovery.controller.AsyncZeroconf", local_discovery),
    ):
        asyncio.run(main(Path(folder)))
