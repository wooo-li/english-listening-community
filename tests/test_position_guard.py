"""Reordered queue clocks must not change the saved bookmark or consume a session."""
import asyncio
import io
import json
import logging
from types import SimpleNamespace
import zipfile
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from listening.diagnostics import diagnostics_archive
from listening.engine import Engine
from listening.eventlog import JSONFormatter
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

    def traces(self, kind="trace"):
        return [e for e in self.capture.events if e["event"] == "playback." + kind]

    async def test_trace_retains_fifteen_seconds_and_stops_thirty_after_resume(self):
        for sec in range(1, 22):
            await self.report(sec)
        self.assertFalse(self.traces())
        self.assertFalse(self.traces("trace_sample"))
        await self.engine.command("plan_3", "pause")
        paused = next(e for e in self.capture.events if e["event"] == "session_paused")
        samples = paused["trace_before"]
        self.assertEqual([s["queue"]["seconds"] for s in samples], list(range(6, 22)))
        self.assertEqual(samples[-1]["queue"]["rate"], 1)
        self.assertIsNone(samples[-1]["queue"]["speed"])
        self.clock.advance(9)
        await self.engine.command("plan_3", "play")
        for sec in range(1, 36):
            await self.report(21+sec)
        self.assertEqual([t["trigger"] for t in self.traces()], ["resume"])
        after = self.traces("trace_sample")
        self.assertEqual(len(after), 30)
        self.assertNotIn("rate", after[0]["queue"])
        self.assertEqual(after[-1]["monotonic"]-self.traces()[0]["monotonic"], 30)
        self.assertNotIn("trace", str(self.store.get("engine:active")))

    async def test_trace_holds_raw_jump_then_seek_reanchors_rates(self):
        await self.resume()
        await self.report(709.272)
        self.assertEqual(self.traces("trace_sample")[-1]["queue"]["seconds"], 709.272)
        self.assertEqual(self.traces()[-1]["trigger"], "ahead")
        self.assertIsNone(self.reports()[0]["playback_speed"])
        self.assertEqual(self.reports()[0]["effective_speed"], 1)
        await self.engine.seek("plan_3", 644, self.plan()["seek"]["track_token"])
        await self.engine.tick()
        self.assertIn("seek", [e["trigger"] for e in self.traces()])
        self.assertIn("seek_confirmed", [e["trigger"] for e in self.traces()])
        await self.report(645)
        self.assertNotIn("rate", self.traces("trace_sample")[-1]["queue"])
        self.assertEqual(self.plan()["progress"]["position"], 645)

    async def test_cached_player_reports_use_the_sample_clock_after_seek(self):
        # Relative MA timestamps and positions from a real AirPlay seek.
        readings = iter([(0, .181)] * 4 + [(12.006, 12.186), (13.006, 13.184)])

        async def player(_):
            timestamp, position = next(readings)
            return {"elapsed_time": position, "elapsed_time_last_updated": 1000 + timestamp,
                    "playback_state": "playing"}

        trace = self.engine._trace
        trace.read_player = player
        for gap in (0, 3.022, 3.031, 3.029, 3.023, 3.027):
            self.clock.advance(gap)
            await trace._probe("private-player", trace.epoch)
            sample = trace.player[1]
            if sample["seconds"] == .181:
                self.assertNotIn("rate", sample)
            elif sample["seconds"] == 12.186:
                self.assertEqual(sample["interval"], 12.006)
                self.assertEqual(sample["rate"], 1)
                self.assertEqual(sample["interval_source"], "reported_at")
            else:
                self.assertEqual(sample["interval"], 1)
                self.assertEqual(sample["rate"], .998)
            self.assertEqual(trace.fast_intervals, 0)

    async def test_stale_trace_readings_and_clock_changes_do_not_invent_speed(self):
        def read(now, seconds, updated):
            raw = {"elapsed_time": seconds, "elapsed_time_last_updated": updated}
            return self.engine._trace._reading("queue", raw, now, "playing")

        self.assertNotIn("rate", read(1, 20, 101))
        self.assertTrue(read(2, 20, 101)["cached"])
        self.assertTrue(read(3, 4, 95)["out_of_order"])
        self.assertEqual(read(4, 23, 104)["rate"], 1)
        self.assertNotIn("rate", read(5, 24, 200))
        self.assertNotIn("rate", read(6, 25, None))
        fallback = read(7, 26, None)
        self.assertEqual((fallback["interval_source"], fallback["rate"]), ("monotonic", 1))
        self.assertNotIn("rate", read(8, 27, 203))
        self.assertNotIn("rate", read(60, 79, 204))

    async def test_cached_poll_between_two_fast_reports_is_not_a_third_measurement(self):
        samples = iter([1, 4, 4, 10])

        async def player(_):
            timestamp = next(samples)
            return {"elapsed_time": 2 * timestamp, "elapsed_time_last_updated": timestamp,
                    "playback_state": "playing"}

        self.engine._trace.read_player = player
        for sec in range(1, 13):
            await self.report(sec)
            await asyncio.sleep(0)
            if sec <= 10:
                self.assertFalse(self.traces())
        self.assertEqual([e["trigger"] for e in self.traces()], ["player_clock_fast"])
        self.assertEqual(self.traces()[0]["before"][-1]["player"]["rate"], 2)
        self.assertEqual(self.plan()["progress"]["position"], 12)

    async def test_player_clock_fast_even_when_queue_and_progress_are_normal(self):
        async def fast(_):
            return {"elapsed_time": 2*(self.clock.mono-100), "playback_state": "playing",
                    "elapsed_time_last_updated": self.clock.mono, "name": "private-player"}
        self.engine._trace.read_player = fast
        for sec in range(1, 10):
            await self.report(sec)
            await asyncio.sleep(0)
        self.assertEqual([e["trigger"] for e in self.traces()], ["player_clock_fast"])
        sample = self.traces()[0]["before"][-1]
        self.assertEqual(sample["queue"]["rate"], 1)
        self.assertEqual(sample["player"]["rate"], 2)
        self.assertEqual(sample["player"]["age"], 1)
        self.assertEqual(self.plan()["progress"]["position"], 9)
        self.assertNotIn("private-", str(self.traces()))

    async def test_export_formats_are_bounded_private_and_match_the_current_output(self):
        def fmt(hz, codec):
            return {"sample_rate": hz, "codec_type": codec, "bit_depth": 16, "channels": 2,
                    "output_format_str": "private-output", "url": "https://private-url"}
        self.ma.current["flow_mode"] = True
        self.ma.items[0]["streamdetails"] = {
            "audio_format": fmt(44100, "mp3"), "path": "/private-file",
            "audio_processing": {
                "queue_processing": {"pcm_format": fmt(48000, "f32le"), "playback_speed": 1.0},
                "outputs": [{"player_ids": ["private-other"], "output_format": fmt(96000,"aac")},
                            {"player_ids": ["private-player"], "output_format": fmt(48000,"flac")}],
            }}
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root/"logs").mkdir()
        handler = logging.FileHandler(root/"logs/listening.jsonl")
        handler.setFormatter(JSONFormatter())
        log = logging.getLogger("listening.events")
        log.addHandler(handler)
        self.addCleanup(handler.close)
        self.addCleanup(log.removeHandler, handler)
        for sec in range(1, 19):
            await self.report(sec)
        self.engine.export_playback_trace()
        config = SimpleNamespace(data_dir=root, log_files=1, log_max_bytes=1024*1024,
                                 log_level="INFO", timezone="UTC")
        body, _ = diagnostics_archive(config, self.engine.states())
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            raw = z.read("logs/listening.jsonl").decode()
        self.assertNotIn("private-", raw)
        trace = next(row for row in map(json.loads, raw.splitlines()) if row["event"] == "playback.trace")
        self.assertEqual(trace["trigger"], "export")
        self.assertEqual(len(trace["before"]), 16)
        audio = trace["before"][-1]["audio"]
        self.assertTrue(audio["flow"])
        self.assertEqual(audio["source"]["sample_rate"], 44100)
        self.assertEqual(audio["pcm"]["codec_type"], "f32le")
        self.assertEqual(audio["output"]["codec_type"], "flac")
        self.assertEqual(audio["processing_speed"], 1)

    async def test_bad_audio_metadata_and_failed_player_lookup_do_not_break_playback(self):
        async def broken(_):
            raise RuntimeError("private-secret")
        self.ma.items[0]["streamdetails"] = {
            "audio_format": {"sample_rate": 10**500, "codec_type": "private-codec"},
            "audio_processing": {"outputs": [None, "private-output", {"player_ids": 23}]}}
        self.engine._trace.read_player = broken
        await self.report(1)
        await asyncio.sleep(0)
        self.assertEqual(await self.report(2), 2)
        self.engine.export_playback_trace()
        sample = self.traces()[-1]["before"][-1]
        self.assertEqual(sample["player"]["status"], "unavailable")
        self.assertIsNone(sample["audio"]["source"]["sample_rate"])
        self.assertIsNone(sample["audio"]["output"])
        self.assertNotIn("private-", str(self.traces()))

    async def test_probe_never_blocks_tick_or_reuses_pre_seek_result(self):
        gate = asyncio.Event()
        calls = []
        async def slow(_):
            calls.append(1)
            await gate.wait()
            return {"elapsed_time": 709, "state": "playing"}
        self.engine._trace.read_player = slow
        await self.report(1)
        await asyncio.sleep(0)
        await self.report(5, 4)
        self.assertEqual(calls, [1])
        await self.engine.seek("plan_3", 50, self.plan()["seek"]["track_token"])
        gate.set()
        await asyncio.sleep(0)
        await self.engine.tick()
        await self.report(51)
        self.assertIsNone(self.traces("trace_sample")[-1]["player"])
        await self.engine.close()
        self.assertTrue(self.engine._trace.task.done())

    async def test_processing_speed_differs_from_queue_without_charging_more(self):
        self.ma.current["playback_speed"] = 1
        self.ma.items[0]["streamdetails"] = {
            "audio_processing": {"queue_processing": {"playback_speed": 2}}}
        before = self.plan()["session"]["remaining_seconds"]
        for sec in (1, 2, 3):
            await self.report(sec)
        self.assertEqual([e["trigger"] for e in self.traces()], ["processing_speed_changed"])
        sample = self.traces()[0]["before"][-1]
        self.assertEqual(sample["audio"]["processing_speed"], 2)
        self.assertEqual(sample["queue"]["speed"], 1)
        self.assertEqual(before - self.plan()["session"]["remaining_seconds"], 3)

    async def test_new_session_and_output_never_inherit_samples_or_rates(self):
        await self.report(1)
        trace = self.engine._trace
        different = dict(self.engine._active, player_id="new-private-player", session_id="second")
        trace.observe(different, 0, {"elapsed_time": 12, "state": "playing"},
                      {"source": {"codec_type": "private-codec"}, "title": "private-title"})
        trace.export_recent()
        event = self.traces()[-1]
        self.assertEqual(event["session_id"], "second")
        self.assertEqual(len(event["before"]), 1)
        self.assertNotIn("rate", event["before"][0]["queue"])
        self.assertNotIn("private-", str(event))

    async def test_timeout_and_repeated_player_timestamps_are_not_fast_clocks(self):
        async def repeated(_):
            return {"elapsed_time": 2*self.clock.mono, "elapsed_time_last_updated": 60,
                    "state": "playing"}
        self.engine._trace.read_player = repeated
        for sec in range(1, 10):
            await self.report(sec)
            await asyncio.sleep(0)
        self.assertFalse(self.traces())
        async def timed_out(_):
            raise TimeoutError
        self.engine._trace.read_player = timed_out
        await self.report(10)
        await asyncio.sleep(0)
        await self.report(11)
        self.engine.export_playback_trace()
        samples = self.traces()[-1]["before"]
        self.assertNotIn("rate", samples[8]["player"])
        self.assertEqual(samples[-1]["player"]["status"], "timeout")

    async def test_warning_level_disables_extra_reads(self):
        logger = logging.getLogger("listening.events")
        logger.setLevel(logging.WARNING)
        await self.report(1)
        await self.report(709)
        self.assertIsNone(self.engine._trace.task)
        self.assertFalse(self.traces())
        self.assertEqual(self.reports()[0]["reason"], "ahead")
