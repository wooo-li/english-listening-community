"""Isolated control/session tests. No hardware output, MA credentials or public URLs."""

import asyncio
import json
import os
import shutil
import tempfile
import threading
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from test_engine import FakeMA

from cuckoocue.audio_engine.mp3 import RATE, DecodeError
from cuckoocue.audio_engine.timeline import Clip, Timeline
from listening.audio_stream import PREFIX, AudioStreams, byte_range, wav_header
from listening.engine import ANNOUNCEMENT_DIR, Engine
from listening.eventlog import JSONFormatter, log_context
from listening.playback import PlaybackError
from listening.store import Store
from listening.virtual_audio import VirtualAudio


class PCM:
    def __init__(self, sources=None):
        self.sources = sources

    def frames(self, name):
        return {"start": 2, "end": 5, "complete": 8}.get(name, 18 if name.endswith("/1") else 90) * RATE

    def chunks(self, timeline, start, stop):
        for n in range(start, stop, 64):
            yield b"".join(frame.to_bytes(4, "little") for frame in range(n, min(stop, n + 64)))


class StreamTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.now = 0
        self.streams = AudioStreams(lambda: self.now)
        self.timeline = Timeline((Clip("x", 201),), RATE)
        app = web.Application()
        app.router.add_get(PREFIX + "{token}.wav", self.streams.serve)
        self.client = TestClient(TestServer(app))
        self.addAsyncCleanup(self.client.close)
        await self.client.start_server()
        self.path = self.publish()

    def publish(self, offset=0):
        return self.streams.publish("http://localhost", PCM(), self.timeline, offset).split("localhost")[1]

    async def test_first_get_and_first_pcm_are_distinct_private_and_once_per_stream(self):
        with log_context(start_attempt_id="attempt-a", unrelated="private-value"):
            path = self.publish()
        with self.assertLogs("listening.events", level="INFO") as logs:
            async with self.client.head(path) as response:
                self.assertEqual(response.status, 200)
            async with self.client.get(path, headers={"Range": "bytes=9876-"}) as response:
                self.assertEqual(response.status, 416)
            self.now = .125
            async with self.client.get(path, headers={"Range": "bytes=0-43"}) as response:
                self.assertEqual(len(await response.read()), 44)
            self.now = .75
            for _ in range(2):
                async with self.client.get(path, headers={"Range": "bytes=47-"}) as response:
                    await response.read()
            with log_context(start_attempt_id="attempt-b"):
                second = self.publish()
            async with self.client.get(second) as response:
                await response.read()
        self.assertEqual([r.event_name for r in logs.records], ["audio.first_request", "audio.first_pcm"] * 2)
        events = [r.event_fields for r in logs.records]
        self.assertEqual([e["since_publish_ms"] for e in events], [125, 750, 0, 0])
        self.assertEqual([e["byte_offset"] for e in events], [0, 47, 0, 44])
        self.assertEqual([e["start_attempt_id"] for e in events], ["attempt-a"]*2 + ["attempt-b"]*2)
        for private in ("private-value", path.split("/")[-1][:-4], "localhost"):
            self.assertNotIn(private, str(events))

    async def test_ranges_across_header_frames_suffix_and_eof(self):
        reference = wav_header(201) + b"".join(PCM().chunks(None, 0, 201))
        async with self.client.head(self.path) as response:
            self.assertEqual(response.content_length, len(reference))
            self.assertEqual(await response.read(), b"")
        async with self.client.get(self.path) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(await response.read(), reference)
        for value, start, stop in (
            ("0-0", 0, 1),
            ("41-53", 41, 54),
            ("56-650", 56, 651),
            ("57-", 57, 848),
            ("-9", 839, 848),
            ("846-900", 846, 848),
        ):
            async with self.client.get(self.path, headers={"Range": "bytes=" + value}) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(response.headers["Content-Range"], f"bytes {start}-{stop - 1}/848")
                self.assertEqual(await response.read(), reference[start:stop])
        for bad in ("0-1,2-3", "848-", "-0", "-", "20-11", "xx"):
            with self.assertRaises(web.HTTPRequestRangeNotSatisfiable):
                byte_range("bytes=" + bad, 848)

    async def test_replacement_resume_expiry_and_revocation(self):
        new = self.publish(100)
        self.assertEqual((await self.client.get(self.path)).status, 410)
        async with self.client.get(new) as r:
            self.assertEqual(await r.read(), wav_header(101) + b"".join(PCM().chunks(None, 100, 201)))
        self.now = 1300
        self.assertEqual((await self.client.get(new)).status, 410)
        new = self.publish()
        self.streams.revoke()
        self.assertEqual((await self.client.get(new)).status, 410)

    async def test_revocation_during_decode_does_not_return_the_old_body(self):
        started, release = threading.Event(), threading.Event()

        class Slow(PCM):
            def chunks(self, *args):
                started.set()
                release.wait(3)
                yield from super().chunks(*args)

        self.streams.current.renderer = Slow()
        async with self.client.get(self.path) as response:
            self.assertTrue(await asyncio.to_thread(started.wait, 2))
            new = self.publish()
            release.set()
            with self.assertRaises(aiohttp.ClientPayloadError):
                await asyncio.wait_for(response.read(), 3)
        self.assertEqual((await self.client.head(new)).status, 200)


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch("listening.virtual_audio.Renderer", PCM))
        self.now = datetime(2026, 12, 30, 18, tzinfo=UTC)
        self.mono = 500
        self.ma = FakeMA()
        self.store = Store(Path(self.enterContext(tempfile.TemporaryDirectory())) / "test.sqlite")
        self.addCleanup(self.store.close)
        self.engine = Engine(
            self.store, self.ma, "test-speaker", now=lambda: self.now, monotonic=lambda: self.mono
        )
        self.audio = self.engine.audio = VirtualAudio(
            lambda key: Path("fixture.mp3"), lambda: "http://localhost:8098", ANNOUNCEMENT_DIR
        )
        self.plan = "plan_1"
        self.state = self.engine._state(self.plan)
        self.config = self.state["config"]
        self.config.update(
            playlist_uri="library://playlist/1",
            track_repeats=1,
            group_rounds=1,
            announcements=True,
            announcement_language="en",
            manual_time_mode="shared",
        )
        self.config["days"]["wed"]["minutes"] = 1
        self.state["daily"].update(initialized=True, target_seconds=60, played_seconds=40)
        self.ma.playlists["library://playlist/1"][0]["duration"] = 18
        self.ma.playlists["library://playlist/1"][1]["duration"] = 90

    def view(self):
        return self.engine.get_plan(self.plan)

    async def play(self):
        return await self.engine.command(self.plan, "play")

    async def tick(self, seconds, position, state="playing", ended=False):
        self.advance_clock(seconds)
        self.ma.select(0, position, state, ended)
        await self.engine.tick()

    def configure_long_schedule(self):
        self.config["enabled"] = True
        self.config["days"]["wed"].update(minutes=30, start="18:00", enabled=True)
        self.state["daily"].update(target_seconds=1800, played_seconds=0)
        self.ma.playlists["library://playlist/1"][0]["duration"] = 2000
        frames = PCM.frames

        def duration(reader, name):
            if name == "start":
                return round(4.298 * RATE)
            return 2000 * RATE if name.endswith("/1") else frames(reader, name)

        self.enterContext(patch.object(PCM, "frames", duration))

    def advance_clock(self, seconds):
        self.mono += seconds
        self.now += timedelta(seconds=seconds)

    async def pause_scenario(self, delay):
        # Same start, first observation, checkpoint and suspension in both cases.
        # Only the instant of the last sample and MA's acknowledgement delay differ.
        self.configure_long_schedule()
        prepare = self.audio.prepare
        start = self.engine.playback.start
        pause = self.engine.playback.pause

        async def preparing(*args):
            self.advance_clock(2.286)
            return await prepare(*args)

        async def starting(*args):
            self.advance_clock(6.135)
            await start(*args)

        async def delayed_pause(player):
            self.advance_clock(delay)
            await pause(player)

        with self.assertLogs("listening.events", level="INFO") as logs:
            self.advance_clock(.359)
            with patch.object(self.audio, "prepare", preparing), patch.object(self.engine.playback, "start", starting):
                await self.engine.tick()
            token = self.audio.streams.current.token
            await self.tick(1.007, 5.865)
            for second in range(1, 49):
                self.ma.current["elapsed_time_last_updated"] = 1000 + second
                await self.tick(1, 5.865 + second)
            await self.tick(.023, 53.888)
            if not delay:
                await self.tick(7.512, 53.888)
            with patch.object(self.engine.playback, "pause", delayed_pause):
                await self.engine.control(self.plan, "pause")
            self.advance_clock(1.918)
            with patch.object(self.engine.playback, "player", AsyncMock(return_value={"state": "paused"})):
                await self.engine.tick()
        events = {r.event_name: r.event_fields for r in logs.records}
        samples = [r.event_fields for r in logs.records if r.event_name == "audio.clock"]
        first, last = samples[0], samples[-1]
        paused = events["session_paused"]
        timing = paused["pause_timing"]
        start_ack = events["session_start_acknowledged"]
        self.assertEqual(events["schedule_start_requested"]["delay_seconds"], .359)
        self.assertEqual(start_ack["start_monotonic"], 500.359)
        self.assertEqual(start_ack["startup"]["prepare_ms"], 2286)
        self.assertEqual(start_ack["monotonic"], 508.78)
        self.assertEqual(events["session_playing_confirmed"]["monotonic"], 509.787)
        self.assertEqual(timing["logged"], 565.322)
        self.assertTrue(first["first_body_sample"])
        self.assertEqual(first["heard_seconds"], 1.567)
        self.assertEqual(first["intro_seconds"], 4.298)
        self.assertEqual(first["start_attempt_id"], start_ack["start_attempt_id"])
        self.assertTrue(last["final_sample"])
        self.assertEqual(last["monotonic"], timing["sample"])
        self.assertEqual(last["heard_seconds"], 49.59)
        self.assertAlmostEqual(timing["logged"] - first["monotonic"], 55.535)
        self.assertEqual(last["body_growth"], 48.023)
        self.assertTrue(last["queue"]["cached"])
        self.assertAlmostEqual(self.view()["progress"]["position"], 49.59, places=3)
        self.assertAlmostEqual(self.view()["session"]["remaining_seconds"], 1750.41, places=3)
        self.assertAlmostEqual(self.view()["daily"]["listening_seconds"]["scheduled"], 49.59, places=3)
        self.assertTrue(0 < len(paused["trace_before"]) <= 16)
        self.assertTrue(all(0 <= timing["sample"] - s["monotonic"] <= 15 for s in paused["trace_before"]))
        self.assertEqual(paused["pause_requested_monotonic"], timing["begin"])
        confirmed = events["playback_control_confirmed"]
        self.assertEqual(confirmed["control_request_id"], paused["request_id"])
        self.assertAlmostEqual(confirmed["monotonic"] - timing["ack"], 1.918)
        rendered = "".join(JSONFormatter().format(r) for r in logs.records)
        self.assertNotIn('"truncated":true', rendered)
        for private in (token, "fixture.mp3", "test-speaker", "library://", "localhost"):
            self.assertNotIn(private, rendered)
        return last, timing

    async def test_pause_delayed_ack_does_not_look_like_clock_drift(self):
        last, timing = await self.pause_scenario(7.512)
        self.assertEqual(last["gap_seconds"], 0)
        self.assertEqual(timing["sample_age_ms"], 7512)
        self.assertEqual(timing["ma_pause_ms"], 7512)

    async def test_stalled_ma_report_has_same_checkpoint_but_different_gap(self):
        last, timing = await self.pause_scenario(0)
        self.assertEqual(last["gap_seconds"], 7.512)
        self.assertEqual(timing["sample_age_ms"], 0)
        self.assertEqual(timing["ma_pause_ms"], 0)

    async def test_pause_wait_and_queue_latency_precede_the_final_sample(self):
        await self.play()
        await self.tick(5, 5)
        queue = self.engine.playback.queue

        async def slow_read(player):
            self.advance_clock(.5)
            self.ma.select(0, 7)
            return await queue(player)

        with self.assertLogs("listening.events", level="INFO") as logs:
            with patch.object(self.engine.playback, "queue", slow_read):
                async with self.engine._lock:
                    pause = asyncio.create_task(self.engine.control(self.plan, "pause"))
                    await asyncio.sleep(0)
                    self.advance_clock(1.5)
                await pause
        paused = next(r.event_fields for r in logs.records if r.event_name == "session_paused")
        timing = paused["pause_timing"]
        self.assertEqual(timing["begin"] - paused["pause_requested_monotonic"], 1.5)
        self.assertEqual(timing["sample"] - timing["begin"], .5)
        self.assertEqual(timing["sample_age_ms"], 0)
        self.assertEqual(self.view()["progress"]["position"], 5)

    async def test_clock_lead_rewind_buffer_and_new_attempt(self):
        with self.assertLogs("listening.events", level="INFO") as logs:
            await self.play()
            await self.tick(1, 5.865)
            await self.tick(3, 4)
            await self.tick(1, 3)
            await self.tick(1, 4, "buffering")
            await self.tick(1, 5)
            await self.engine.command(self.plan, "pause")
            self.mono += 60
            await self.play()
            await self.tick(1, 1)
        samples = [r.event_fields for r in logs.records if r.event_name == "audio.clock"]
        self.assertEqual(samples[0]["reported_lead"], 4.865)
        self.assertEqual(samples[0]["heard_seconds"], 0)
        self.assertLess(samples[2]["queue"]["rate"], 0)
        self.assertEqual(samples[2]["credited_seconds"], 0)
        self.assertEqual(samples[3]["queue"]["state"], "buffering")
        self.assertEqual(samples[3]["credited_seconds"], 0)
        self.assertNotEqual(samples[0]["start_attempt_id"], samples[-1]["start_attempt_id"])
        self.assertEqual(samples[-1]["gap_seconds"], 0)

    async def test_repeated_stalls_widen_gap_until_position_catches_up(self):
        with self.assertLogs("listening.events", level="INFO") as logs:
            await self.play()
            for second, position in enumerate((3, 3, 3, 4, 7), start=1):
                self.ma.current.update(elapsed_time_last_updated=1000 + second,
                                       local_sample_time=self.now.timestamp() + .75)
                await self.tick(3 if second == 1 else 1, position)
        samples = [r.event_fields for r in logs.records if r.event_name == "audio.clock"]
        self.assertEqual([s["gap_seconds"] for s in samples], [0, 1, 2, 2, 0])
        self.assertEqual([s["credited_seconds"] for s in samples], [1, 0, 0, 1, 3])
        self.assertEqual(samples[1]["queue"]["reported_at"], 1002)
        self.assertEqual(samples[1]["observed_at"] - samples[1]["queue"]["local_sample_time"], .25)

    async def test_full_schedule_clock_is_bounded_and_excludes_cues(self):
        with self.assertLogs("listening.events", level="INFO") as logs:
            self.configure_long_schedule()
            await self.engine.tick()
            for second in range(1, 1805):
                await self.tick(1, second)
            await self.tick(.298, 1804.298)
            # At 44.1 kHz the final millisecond-rounded timestamp is just short
            # of the true boundary. Another EOF poll must not charge the outro.
            await self.tick(5, 1809.298, "idle", True)
            await self.tick(1, 0, "idle", True)
        samples = [r.event_fields for r in logs.records if r.event_name == "audio.clock"]
        self.assertLessEqual(len(samples), 65)
        self.assertGreaterEqual(len(samples), 60)
        self.assertTrue(all(s.get("gap_seconds", 0) == 0 for s in samples))
        self.assertEqual(samples[-1]["heard_seconds"], 1800)
        self.assertEqual(samples[-1]["phase"], "outro")
        self.assertEqual([s["remaining_frames"] for s in samples[-2:]], [1, 0])
        self.assertIsNone(self.engine._active)
        self.assertNotIn("gap_seconds", samples[-1])
        self.assertEqual(self.view()["daily"]["listening_seconds"]["scheduled"], 1800)
        self.assertEqual(self.view()["session"]["remaining_seconds"], 0)
        self.assertEqual(self.view()["progress"]["position"], 1797)

    async def test_one_queue_item_with_cues_and_cross_track_checkpoint(self):
        await self.play()
        self.assertEqual(self.view()["audio_phase"], "preparing")
        self.assertEqual(len(self.ma.items), 1)
        self.assertFalse(getattr(self.ma, "announcements", []))
        self.assertNotIn(self.audio.streams.current.token, json.dumps(self.store.get("engine:active")))
        await self.tick(1, 1)
        self.assertEqual(self.view()["audio_phase"], "intro")
        self.assertFalse(self.view()["seek"]["available"])
        await self.tick(3, 4)
        self.assertEqual(self.view()["session"]["remaining_seconds"], 18)
        await self.tick(17, 21)
        self.assertEqual(self.view()["progress"]["track_index"], 1)
        self.assertEqual(self.view()["audio_phase"], "fade")
        self.assertNotIn("skip_track", self.view()["actions"])
        await self.tick(1, 22)
        self.assertEqual(self.view()["audio_phase"], "outro")
        self.assertEqual(self.view()["progress"]["position"], 17)
        self.assertEqual(self.view()["daily"]["played_seconds"], 60)
        await self.tick(4, 26)
        self.assertTrue(self.engine._active)
        await self.tick(1, 27, "idle", True)
        self.assertIsNone(self.engine._active)
        self.assertIsNone(self.audio.streams.current)
        self.assertEqual(self.view()["progress"]["track_index"], 0)
        self.assertEqual(self.view()["daily"]["listening_seconds"]["manual"], 20)
        self.assertFalse(getattr(self.ma, "announcements", []))

    async def test_pause_resume_does_not_replay_intro_or_spend_pause_time(self):
        await self.play()
        await self.tick(6.25, 6.25)
        await self.engine.command(self.plan, "pause")
        self.assertIsNone(self.audio.streams.current)
        self.assertEqual(self.view()["progress"]["position"], 4.25)
        self.mono += 45
        await self.play()
        self.assertEqual(self.audio.streams.current.offset, round(6.25 * RATE))
        await self.tick(2, 2)
        self.assertEqual(self.view()["progress"]["position"], 6.25)
        self.assertEqual(self.view()["session"]["remaining_seconds"], 13.75)

    async def test_choose_track_replaces_virtual_stream_without_credit_or_opening(self):
        await self.play()
        self.assertFalse(self.view()["can_select_track"])
        await self.tick(6, 6)
        menu = await self.engine.plan_tracks(self.plan)
        first = self.audio.streams.current
        await self.engine.select_track(self.plan, menu["track_token"], 1)
        self.assertIsNot(first, self.audio.streams.current)
        self.assertIsNone(self.audio.streams.current.timeline.intro)
        self.assertEqual(self.view()["session"]["remaining_seconds"], 16)
        await self.tick(2, 2)
        self.assertEqual(self.view()["progress"]["position"], 2)
        menu = await self.engine.plan_tracks(self.plan)
        await self.engine.select_track(self.plan, menu["track_token"], 0)
        self.assertEqual(self.view()["session"]["remaining_seconds"], 14)
        self.assertEqual(self.view()["progress"]["position"], 0)

    async def test_seek_and_skip_rotate_resources_without_credit(self):
        await self.play()
        await self.tick(6, 6)
        first = self.audio.streams.current
        await self.engine.seek(self.plan, 10, self.view()["seek"]["track_token"])
        self.assertIsNot(first, self.audio.streams.current)
        self.assertFalse(self.audio.streams.current.timeline.intro)
        self.assertEqual(self.view()["session"]["remaining_seconds"], 16)
        await self.tick(2, 2)
        self.assertEqual(self.view()["progress"]["position"], 12)
        await self.engine.skip_track(self.plan, self.view()["seek"]["track_token"])
        self.assertEqual(self.view()["progress"]["track_index"], 1)
        await self.tick(2, 2)
        self.assertEqual(self.view()["session"]["remaining_seconds"], 12)

    async def test_bad_source_uses_standard_path_before_playing(self):
        self.audio.resolve = lambda key: Path("other.flac")
        await self.play()
        self.assertEqual(self.view()["audio_phase"], "standard")
        self.assertEqual(len(self.ma.items), 2)
        self.assertEqual(len(self.ma.announcements), 1)

    async def test_early_decode_failure_and_foreign_output_do_not_restart(self):
        await self.play()
        await self.tick(5, 5)
        self.audio.streams.current.failed = True
        await self.engine.tick()
        self.assertEqual(self.view()["playback_state"], "Paused")
        self.assertEqual(self.ma.serial, 1)
        await self.play()
        self.ma.current["current_item"]["queue_item_id"] = "other"
        await self.engine.tick()
        self.assertIsNone(self.audio.streams.current)
        self.assertEqual(self.ma.current["state"], "playing")
        self.assertEqual(self.view()["progress"]["position"], 3)

    async def test_recovery_never_maps_stream_elapsed_to_source(self):
        await self.play()
        await self.tick(8, 8)
        self.ma.select(0, 17)
        fresh = Engine(self.store, self.ma, "test-speaker", now=lambda: self.now)
        await fresh.tick()
        self.assertEqual(fresh.get_plan(self.plan)["progress"]["position"], 6)
        self.assertEqual(fresh.get_plan(self.plan)["playback_state"], "Paused")

    async def test_tail_drain_does_not_stop_at_predicted_duration(self):
        await self.play()
        await self.tick(22, 22)
        await self.tick(5, 27)
        self.assertEqual(self.view()["audio_phase"], "outro")
        self.assertEqual(self.ma.current["state"], "playing")
        await self.tick(1, 0, "idle", True)
        self.assertIsNone(self.engine._active)
        self.assertFalse(any(c == "player_queues/pause" for c, _ in self.ma.calls))

    async def test_final_track_uses_complete_and_waits_for_tail(self):
        self.ma.playlists["library://playlist/1"].pop()
        await self.play()
        await self.tick(20, 20)
        self.assertEqual(self.audio.run.model.timeline.outro.source, "complete")
        self.assertEqual(self.view()["audio_phase"], "outro")
        await self.tick(8, 28, "idle", True)
        self.assertTrue(self.view()["progress"]["completed"])
        self.assertEqual(self.view()["daily"]["listening_seconds"]["manual"], 18)
        self.assertIsNone(self.engine._active)

    async def test_unavailable_recovers_without_accepting_offline_advance(self):
        await self.play()
        await self.tick(5, 5)
        self.ma.current["available"] = False
        await self.tick(10, 15)
        self.assertIsNone(self.audio.streams.current)
        self.ma.current["available"] = True
        await self.engine.tick()
        self.assertEqual(self.view()["progress"]["position"], 3)
        self.assertEqual(self.view()["session"]["remaining_seconds"], 17)
        self.assertEqual(self.ma.current["state"], "idle")

    async def test_stall_pauses_without_spending_idle_time(self):
        await self.play()
        await self.tick(6, 6)
        await self.tick(26, 6)
        self.assertIsNone(self.engine._active)
        self.assertEqual(self.view()["session"]["remaining_seconds"], 16)
        self.assertEqual(self.ma.serial, 1)

    async def test_mid_fade_resume_and_buffering_are_not_a_second_opening(self):
        await self.play()
        await self.tick(20, 20)
        await self.engine.command(self.plan, "pause")
        await self.play()
        self.assertEqual(self.audio.streams.current.offset, 20 * RATE)
        await self.tick(1, 0, "buffering")
        await self.tick(1, 1)
        self.assertEqual(self.view()["audio_phase"], "fade")
        self.assertEqual(self.view()["session"]["remaining_seconds"], 1)
        await self.tick(1, 2)
        self.assertEqual(self.view()["progress"]["position"], 17)

    async def test_failed_load_with_busy_output_does_not_start_another_queue(self):
        async def busy(player, uris):
            self.ma.current["state"] = "playing"
            raise PlaybackError("Queue state changed")

        self.engine.playback.prepare = AsyncMock(side_effect=busy)
        with self.assertRaises(PlaybackError):
            await self.play()
        self.assertEqual(self.engine.playback.prepare.await_count, 1)
        self.assertIsNone(self.audio.streams.current)
        self.assertFalse(any(c == "player_queues/play_index" for c, _ in self.ma.calls))

    async def test_failed_ma_load_retries_original_once_before_start(self):
        original = self.engine.playback.prepare

        async def prepare(player, uris):
            if uris[0].startswith("builtin://"):
                raise PlaybackError("Unavailable stream")
            return await original(player, uris)

        self.engine.playback.prepare = prepare
        await self.play()
        self.assertIsNone(self.audio.streams.current)
        self.assertEqual(self.view()["audio_phase"], "standard")
        self.assertEqual(sum(c == "player_queues/play_index" for c, _ in self.ma.calls), 1)

    async def test_no_retry_after_an_ambiguous_start(self):
        async def fail(player, position):
            raise PlaybackError("No response")

        self.engine.playback.start = fail
        with self.assertRaises(PlaybackError):
            await self.play()
        self.assertEqual(self.ma.serial, 1)
        self.assertEqual(len(self.ma.items), 1)
        self.assertEqual(self.state["daily"]["played_seconds"], 40)

    async def test_scheduled_standard_play_for_unmapped_library_item(self):
        self.audio.resolve = lambda _: (_ for _ in ()).throw(ValueError("No local upload"))
        with self.assertLogs("listening.events", level="INFO") as logs:
            await self.engine._start(self.plan, scheduled=True)
            await self.tick(1, 1)
        reasons = [r.event_fields["audio_fallback"] for r in logs.records
                   if r.event_name == "session_playing_confirmed"]
        self.assertEqual(reasons, ["source_not_ready"])
        self.assertEqual(self.view()["audio_phase"], "standard")
        self.assertEqual(self.view()["session"]["kind"], "scheduled")
        self.assertEqual(len(self.ma.announcements), 1)

    async def test_scheduled_silent_cues_and_no_early_credits(self):
        self.config["announcements"] = False
        await self.engine._start(self.plan, scheduled=True)
        self.assertIsNone(self.audio.run.model.timeline.intro)
        self.assertIsNone(self.audio.run.model.timeline.outro)
        await self.tick(9, 0, "buffering")
        self.assertEqual(self.view()["session"]["remaining_seconds"], 20)
        await self.tick(2, 2)
        self.assertEqual(self.view()["daily"]["listening_seconds"]["scheduled"], 2)

    async def test_manual_pause_of_completion_cue_never_restarts_final_track(self):
        self.ma.playlists["library://playlist/1"].pop()
        await self.play()
        await self.tick(21, 21)
        await self.engine.command(self.plan, "pause")
        self.assertTrue(self.view()["progress"]["completed"])
        self.assertIsNone(self.audio.streams.current)
        self.assertEqual(self.view()["daily"]["listening_seconds"]["manual"], 18)

    async def test_old_snapshot_gets_exact_paths_without_reordering(self):
        self.state["progress"]["snapshot"] = list(self.ma.playlists["library://playlist/1"])
        old = self.state["progress"]["snapshot"]
        self.audio.refresh = AsyncMock(
            return_value=[dict(row, audio_uri=f"upload-{row['uri'][-1]}") for row in reversed(old)]
        )
        self.audio.resolve = lambda uri: Path(uri + ".mp3")
        await self.play()
        self.assertEqual(self.audio.run.reader.sources[old[0]["uri"]], Path("upload-1.mp3"))
        self.assertIs(self.state["progress"]["snapshot"], old)
        self.assertNotIn("audio_uri", old[0])

    async def test_scheduler_rechecks_ownership_after_preparing(self):
        original = self.audio.prepare

        async def prepare(*args):
            uri = await original(*args)
            self.ma.current.update(state="playing", current_item={"queue_item_id": "family"})
            return uri

        self.audio.prepare = prepare
        with self.assertRaises(PlaybackError):
            await self.engine._start(self.plan, scheduled=True)
        self.assertIsNone(self.audio.streams.current)
        self.assertEqual(self.ma.serial, 0)


class SystemRuntimeTests(unittest.TestCase):
    def test_required_tools_must_decode_real_samples(self):
        from listening.app import check_system_audio
        for missing in ("ffmpeg", "ffprobe"):
            with (self.subTest(missing=missing), patch("shutil.which", side_effect=lambda x: x != missing),
                  self.assertRaisesRegex(ValueError, missing)):
                check_system_audio()
        with patch("shutil.which", return_value="/test"), patch("cuckoocue.audio_engine.mp3.MP3") as decoder:
            decoder.side_effect = DecodeError("private test path")
            with self.assertRaisesRegex(ValueError, "FFprobe"):
                check_system_audio()
            decoder.side_effect = None
            decoder.return_value.decode.side_effect = DecodeError("private test path")
            with self.assertRaisesRegex(ValueError, "FFmpeg"):
                check_system_audio()
            decoder.return_value.decode.side_effect = None
            decoder.return_value.decode.return_value = bytes(4096 * 4)
            with self.assertRaisesRegex(ValueError, "FFmpeg"):
                check_system_audio()
            decoder.return_value.decode.return_value = bytes([1]) * (4096 * 4)
            check_system_audio()

    def test_image_check_needs_no_household_and_fails_closed(self):
        from listening.__main__ import main
        from contextlib import redirect_stderr, redirect_stdout
        import io

        with (patch("sys.argv", ["listening", "--check-audio"]), patch("listening.config.Config.load") as load,
              redirect_stderr(io.StringIO()) as error, patch("shutil.which", return_value=None),
              self.assertRaises(SystemExit) as exit_code):
            main()
        self.assertNotEqual(exit_code.exception.code, 0)
        self.assertIn("ffmpeg", error.getvalue())
        load.assert_not_called()
        with (patch("sys.argv", ["listening", "--check-audio"]), patch("listening.config.Config.load") as load,
              patch("listening.__main__.check_system_audio") as check, redirect_stdout(io.StringIO())):
            main()
        check.assert_called_once_with()
        load.assert_not_called()

    def test_broken_image_cannot_serve_or_start_scheduling(self):
        from listening.__main__ import main
        from contextlib import redirect_stderr
        import io

        with (patch("sys.argv", ["listening"]), patch("listening.config.Config.load") as load,
              patch("listening.__main__.serve") as serve, patch("shutil.which", return_value=None),
              redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit)):
            load.return_value.auth_mode = "local"
            load.return_value.native = False
            main()
        self.assertIn("ffmpeg", error.getvalue())
        serve.assert_not_called()


class ApplicationTests(unittest.IsolatedAsyncioTestCase):
    async def test_automatic_runtime_and_anonymous_capability_scope(self):
        from listening.app import create_app
        from listening.config import Config

        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "audio").mkdir()
        config = Config(
            ma_url="http://127.0.0.1:9",
            ma_token="unit-test",
            ha_url="",
            public_url="http://127.0.0.1:8098",
            player_id="",
            provider_id="filesystem_local--test",
            audio_root=root / "audio",
            data_dir=root / "state",
            auth_mode="local",
        )
        with patch.dict(os.environ, CUCKOOCUE_AUDIO_ENGINE="0"):
            app = await create_app(config, background=False)
        async with TestClient(TestServer(app)) as client:
            self.assertEqual((await client.get("/api/plans")).status, 401)
            audio = app["engine"].audio
            health = await (await client.get("/health")).json()
            self.assertEqual(health["status"], "ok")
            self.assertTrue(health["audio_engine"])
            self.assertNotIn("audio_runtime", health)
            self.assertEqual((await client.get(PREFIX + "unknown.wav")).status, 410)
            url = audio.streams.publish(config.public_url, PCM(), Timeline((Clip("a", 7),), RATE))
            path = url.split(config.public_url)[-1]
            async with client.get(path) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(len(await response.read()), 44 + 28)
            self.assertEqual((await client.post(path, allow_redirects=False)).status, 302)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "requires FFmpeg and FFprobe")
    async def test_existing_upload_through_app_and_real_wav_endpoint(self):
        from listening.app import create_app
        from listening.config import Config
        from listening.library import LibraryProblem

        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        batch = "a" * 32
        folder = root / "audio" / "imports" / batch
        folder.mkdir(parents=True)
        name = "One 100%.mp3"
        shutil.copyfile(ANNOUNCEMENT_DIR / "en-complete.mp3", folder / name)
        (folder / ".import-manifest.json").write_text(json.dumps({"job_id": batch, "files": [name]}))
        config = Config(
            ma_url="http://127.0.0.1:9",
            ma_token="unit-test",
            ha_url="",
            public_url="http://127.0.0.1:8098",
            player_id="",
            provider_id="filesystem_local--test",
            audio_root=root / "audio",
            data_dir=root / "state",
            auth_mode="local",
        )
        with patch.dict(os.environ):
            os.environ.pop("CUCKOOCUE_AUDIO_ENGINE", None)
            app = await create_app(config, background=False)
        async with TestClient(TestServer(app)) as client:
            ma = app["ma"]
            ma.call = AsyncMock(
                return_value=[
                    dict(
                        uri="library://track/12",
                        name="A",
                        duration=9,
                        provider_mappings=[
                            dict(provider_instance=config.provider_id, item_id=f"imports/{batch}/{name}")
                        ],
                    )
                ]
            )
            tracks = await ma.playlist_tracks("library://playlist/1")
            audio = app["engine"].audio
            self.assertEqual(audio.resolve(tracks[0]["audio_uri"]), folder / name)
            with self.assertRaises(LibraryProblem):
                audio.resolve(f"{config.provider_id}://track/imports/{batch}/%2e%2e/secret.mp3")
            session = dict(
                id="one",
                date="2026-12-30",
                remaining_seconds=5,
                config=dict(
                    announcements=True,
                    announcement_language="zh",
                    track_repeats=1,
                    group_rounds=1,
                    playlist_uri="library://playlist/1",
                ),
            )
            uri = await audio.prepare(
                [dict(tracks[0], track_index=0, repeat_index=0)],
                dict(snapshot=tracks, round_index=0),
                session,
                {},
                True,
                0,
            )
            path = PREFIX + uri.split(PREFIX)[1]
            async with client.get(path) as response:
                wav = await response.read()
                self.assertEqual(wav[:4], b"RIFF")
                self.assertEqual(len(wav), 44 + audio.run.model.timeline.frames * 4)
                self.assertEqual(audio.run.model.heard, 0)
            audio.stop()
            self.assertEqual((await client.get(path)).status, 410)
