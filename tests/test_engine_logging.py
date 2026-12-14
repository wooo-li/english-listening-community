"""Business diagnostics use real fake-player transitions, not log-call mirrors."""

from collections import OrderedDict
import asyncio
import copy
import json
import logging
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from listening import eventlog
from listening.engine import Engine
from listening.ma import MAError
from listening.store import Store
from test_engine import FakeMA, ListeningClock
from test_output_engine import MultiPlayerMA


class EventCapture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.events = []

    def emit(self, record):
        self.events.append({"event": getattr(record, "event_name", record.getMessage()),
                            "level": record.levelname,
                            **copy.deepcopy(getattr(record, "event_fields", {}))})


class EngineLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name) / "plans.sqlite")
        self.clock = ListeningClock(ZoneInfo("Asia/Singapore"))
        self.ma = FakeMA()
        self.ma.playlists["library://playlist/1"] = [
            {"uri": "library://track/1", "name": "PRIVATE TITLE A", "duration": 10},
            {"uri": "library://track/2", "name": "PRIVATE TITLE B", "duration": 10},
            {"uri": "library://track/3", "name": "PRIVATE TITLE C", "duration": 10},
        ]
        self.capture = EventCapture()
        self.logger = logging.getLogger("listening.events")
        self.old_level, self.old_propagate = self.logger.level, self.logger.propagate
        self.logger.setLevel(logging.DEBUG)
        self.logger.propagate = False
        self.logger.addHandler(self.capture)
        self.throttle_patch = patch.object(eventlog, "_throttles", OrderedDict())
        self.throttle_patch.start()
        self.engine = self.make_engine()
        await self.configure()
        self.capture.events.clear()

    def make_engine(self):
        return Engine(self.store, self.ma, "private-output", "Asia/Singapore",
                      now=lambda: self.clock.now, monotonic=lambda: self.clock.mono)

    async def asyncTearDown(self):
        self.logger.removeHandler(self.capture)
        self.logger.setLevel(self.old_level)
        self.logger.propagate = self.old_propagate
        self.throttle_patch.stop()
        self.store.close()
        self.temp.cleanup()

    async def configure(self, **changes):
        config = self.engine.get_plan("plan_1")["config"]
        config.update(name="PRIVATE PLAN NAME", playlist_uri="library://playlist/1",
                      track_repeats=2, group_rounds=2)
        config.update(changes)
        return await self.engine.save_plan("plan_1", config=config)

    def events(self, name, plan_id="plan_1"):
        return [event for event in self.capture.events
                if event["event"] == name and event.get("plan_id") == plan_id]

    def default_events(self):
        return [event for event in self.capture.events if event["level"] != "DEBUG"]

    async def test_default_play_and_pause_stream_is_small_and_observation_is_truthful(self):
        result = await self.engine.command("plan_1", "play")
        # Existing UI/API state is untouched; diagnostics distinguish requested
        # application state from an actual owned queue observation.
        self.assertEqual(result["playback_state"], "Playing")
        initial = self.events("command_result")[-1]
        self.assertEqual(initial["application_state"], "Starting")
        self.assertEqual(initial["outcome"], "awaiting_confirmation")
        self.assertFalse(initial["playback_confirmed"])
        self.assertNotIn("playback_state", initial)
        await self.engine.tick()
        self.assertEqual([e["event"] for e in self.default_events()],
                         ["command_result", "track_started", "session_playing_confirmed"])
        await self.engine.command("plan_1", "play")
        observed = self.events("command_result")[-1]
        self.assertEqual(observed["application_state"], "Playing")
        self.assertEqual(observed["outcome"], "confirmed")
        self.assertTrue(observed["playback_confirmed"])
        self.capture.events.clear()
        await self.engine.command("plan_1", "pause")
        self.assertEqual([e["event"] for e in self.default_events()],
                         ["track_suspended", "session_paused", "command_result"])

    async def test_session_fields_are_kept_at_lifecycle_boundaries_not_every_result(self):
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        metadata = {"session_kind", "shared_budget", "manual_time_mode"}
        confirmed = self.events("session_playing_confirmed")[-1]
        self.assertTrue(metadata.issubset(confirmed))
        self.assertIn("remaining_seconds", confirmed)
        track = self.events("track_started")[-1]
        self.assertTrue({"track_index", "repeat_index", "round_index", "remaining_seconds"}.issubset(track))
        self.assertTrue(metadata.isdisjoint(track))
        await self.engine.command("plan_1", "pause")
        paused = self.events("session_paused")[-1]
        self.assertIn("remaining_seconds", paused)
        self.assertTrue(metadata.isdisjoint(paused))
        await self.configure()
        for event in self.events("command_result") + self.events("plan_saved"):
            self.assertTrue(metadata.isdisjoint(event))
            self.assertNotIn("remaining_seconds", event)

    async def test_start_attempt_correlates_async_confirmation_without_changing_session_id(self):
        with eventlog.log_context(request_id="logical-request-one", source="http"):
            await self.engine.command("plan_1", "play")
        requested = self.events("command_result")[-1]
        await self.engine.tick()
        confirmed = self.events("session_playing_confirmed")[-1]
        self.assertEqual(confirmed["start_attempt_id"], requested["start_attempt_id"])
        self.assertEqual(confirmed["origin_request_id"], "logical-request-one")
        first_attempt, session_id = confirmed["start_attempt_id"], confirmed["session_id"]
        await self.engine.command("plan_1", "pause")
        with eventlog.log_context(request_id="logical-request-two", source="http"):
            await self.engine.command("plan_1", "play")
        await self.engine.tick()
        resumed = self.events("session_playing_confirmed")[-1]
        self.assertNotEqual(resumed["start_attempt_id"], first_attempt)
        self.assertEqual(resumed["session_id"], session_id)
        self.assertEqual(resumed["origin_request_id"], "logical-request-two")
        self.assertEqual(self.store.get("engine:active")["start_attempt_id"], resumed["start_attempt_id"])

    async def test_offline_pause_reports_local_pause_without_claiming_output_stopped(self):
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        self.ma.current.update(available=False, current_item=None, state="idle")
        count = len(self.ma.calls)
        result = await self.engine.command("plan_1", "pause")
        self.assertEqual(result["playback_state"], "Paused")
        paused = self.events("session_paused")[-1]
        self.assertEqual(paused["output_state"], "unknown")
        self.assertFalse(paused["stop_confirmed"])
        self.assertEqual(self.ma.calls[count:], [])
        self.assertFalse(self.events("command_result")[-1]["playback_confirmed"])

    async def test_pause_stop_confirmation_requires_explicit_idle_or_paused_state(self):
        for state in ("idle", "paused", "unknown", None):
            with self.subTest(queue_state=state):
                await self.engine.command("plan_1", "play")
                await self.engine.tick()
                if state is None:
                    self.ma.current.pop("state", None)
                else:
                    self.ma.current["state"] = state
                count = len(self.ma.calls)
                await self.engine.command("plan_1", "pause")
                paused = self.events("session_paused")[-1]
                self.assertEqual(paused["stop_confirmed"], state in ("idle", "paused"))
                self.assertEqual(paused["output_state"], state if state in ("idle", "paused") else "unknown")
                self.assertEqual(paused["confirmation"], "owned_queue_quiet" if state in ("idle", "paused") else "owned_queue_state_unconfirmed")
                self.assertEqual(self.ma.calls[count:], [])

    async def test_repeated_failed_actions_each_keep_one_terse_final_outcome(self):
        self.ma.current["available"] = False
        for number in range(3):
            with eventlog.log_context(request_id="retry-"+str(number)):
                with self.assertRaises(MAError):
                    await self.engine.command("plan_1", "play")
        results = self.events("command_result")
        self.assertEqual(len(results), 3)
        self.assertEqual({event["request_id"] for event in results}, {"retry-0", "retry-1", "retry-2"})
        self.assertTrue(all(event["outcome"] == "failed" and event["reason"] == "player_unavailable" for event in results))
        self.assertTrue(all("error" not in event for event in results))
        self.assertEqual([e["event"] for e in self.default_events()], ["command_result"]*3)

    async def test_unexpected_command_failure_keeps_one_default_exception_chain(self):
        async def broken_queue(_):
            raise RuntimeError("unexpected adapter failure at /private/family/file.mp3")
        self.ma.queue = broken_queue
        with self.assertRaises(RuntimeError):
            await self.engine.command("plan_1", "play")
        records = self.default_events()
        self.assertEqual([e["event"] for e in records], ["command_result"])
        self.assertEqual(records[0]["level"], "ERROR")
        self.assertEqual(records[0]["error"]["chain"][0]["type"], "RuntimeError")
        self.assertNotIn("/private/family", json.dumps(records))

    async def test_skip_and_reset_keep_originating_reason_in_pause_summary(self):
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        await self.engine.command("plan_1", "skip_today")
        skipped = self.events("session_paused")[-1]
        self.assertEqual((skipped["action"], skipped["reason"]), ("skip_today", "skip_today"))
        await self.engine.command("plan_1", "undo_skip")
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        await self.engine.command("plan_1", "reset")
        reset = self.events("session_paused")[-1]
        self.assertEqual((reset["action"], reset["reason"]), ("reset", "progress_reset"))

    async def test_aabbcc_twice_is_reconstructable_from_confirmed_occurrences(self):
        await self.engine.command("plan_1", "play")
        session_id = self.engine.get_plan("plan_1")["session"]["id"]
        self.assertEqual(self.events("track_started"), [])
        for round_index in range(2):
            await self.engine.tick()  # Confirm the round's first actual Playing item.
            for queue_index in range(6):
                self.clock.advance(9.8 if queue_index == 0 else 9.6)
                self.ma.select(queue_index, elapsed=9.8)
                await self.engine.tick()
                self.clock.advance(.4)
                if queue_index < 5:
                    self.ma.select(queue_index+1, elapsed=.2)
                else:
                    self.ma.select(queue_index, elapsed=0, state="idle", ended=True)
                await self.engine.tick()
        expected = [(round_index, track_index, repeat_index)
                    for round_index in range(2) for track_index in range(3) for repeat_index in range(2)]
        started, ended = self.events("track_started"), self.events("track_ended")
        self.assertEqual([(e["round_index"], e["track_index"], e["repeat_index"]) for e in started], expected)
        self.assertEqual([(e["round_index"], e["track_index"], e["repeat_index"]) for e in ended], expected)
        self.assertEqual(len({e["occurrence_id"] for e in started}), 12)
        self.assertTrue(all(e["session_id"] == session_id for e in started+ended))
        self.assertEqual(len(self.events("learning_completed")), 1)
        self.assertEqual(self.events("session_ended")[-1]["reason"], "learning_complete")
        serialized = json.dumps(self.capture.events)
        for private in ("PRIVATE TITLE", "PRIVATE PLAN NAME", "library://", "private-output"):
            self.assertNotIn(private, serialized)

    async def test_request_ack_buffering_and_confirmed_playing_are_distinct(self):
        await self.engine.command("plan_1", "play")
        self.assertEqual(len(self.events("session_start_requested")), 1)
        self.assertEqual(len(self.events("session_start_acknowledged")), 1)
        self.assertEqual(self.events("session_playing_confirmed"), [])
        self.ma.current["state"] = "buffering"
        await self.engine.tick()
        self.assertEqual(self.events("track_started"), [])
        self.ma.current["state"] = "playing"
        await self.engine.tick()
        await self.engine.tick()
        self.assertEqual(len(self.events("session_playing_confirmed")), 1)
        self.assertEqual(len(self.events("track_started")), 1)

    async def test_pause_resume_and_service_recovery_keep_session_and_occurrence(self):
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        self.clock.advance(3)
        self.ma.select(0, elapsed=3)
        await self.engine.tick()
        original = self.engine.get_plan("plan_1")["session"]["id"]
        await self.engine.command("plan_1", "pause")
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["id"], original)
        self.assertEqual(len(self.events("track_started")), 1)
        self.assertEqual(len(self.events("track_resumed")), 1)
        self.assertEqual(self.store.get("engine:active")["session_id"], original)
        self.engine = self.make_engine()
        await self.engine.tick()
        self.assertEqual(self.events("recovery_completed")[-1]["session_id"], original)
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        self.assertEqual(self.events("track_resumed")[-1]["session_id"], original)
        self.assertEqual(self.events("track_resumed")[-1]["occurrence_id"], self.events("track_started")[0]["occurrence_id"])

    async def test_slow_catalog_validation_is_timed_and_private(self):
        config = self.engine.get_plan("plan_1")["config"]
        original = self.ma.playlist_tracks

        async def delayed(uri):
            self.clock.advance(15)
            return await original(uri)

        self.ma.playlist_tracks = delayed
        with self.assertRaises(ValueError):
            await self.engine.create_plan("plan_" + "a" * 32,
                                          dict(config, playlist_uri="library://playlist/404"))
        event, = self.events("plan.catalog_validation", "plan_" + "a" * 32)
        self.assertEqual((event["operation"], event["outcome"], event["elapsed_seconds"]), ("create", "failed", 15))
        self.assertNotIn("PRIVATE", str(event))
        self.assertNotIn("playlist/404", str(event))

    async def test_engine_wait_and_late_schedule_are_observed_separately(self):
        await self.configure(enabled=True)
        self.clock.advance(598)
        await self.engine.tick()
        async with self.engine._lock:
            pending = asyncio.create_task(self.engine.tick())
            await asyncio.sleep(0)
            self.assertFalse(pending.done())
            self.clock.advance(9)
        await pending
        await self.engine.tick()
        wait, = self.events("scheduler.lock_wait", None)
        self.assertEqual((wait["library_operation_at_start"], wait["wait_seconds"]), (None, 9))
        gap, = self.events("scheduler.scan_gap", None)
        self.assertEqual(gap["interval_seconds"], 9)
        request, = self.events("schedule_start_requested")
        self.assertEqual((request["level"], request["delay_seconds"]), ("INFO", 7))
        self.assertFalse(request["was_deferred"])
        self.assertNotIn("PRIVATE", str([wait, gap, request]))

    async def test_future_is_quiet_and_due_disabled_reason_is_once(self):
        await self.engine.tick()
        self.assertEqual(self.events("schedule_due"), [])
        self.clock.advance(600)
        for _ in range(10):
            await self.engine.tick()
        self.assertEqual(len(self.events("schedule_due")), 1)
        self.assertEqual([e["reason"] for e in self.events("schedule_skipped")], ["plan_disabled"])

    async def test_due_skipped_and_deferred_reasons_are_transition_scoped(self):
        await self.configure(enabled=True)
        await self.engine.command("plan_1", "skip_today")
        self.clock.advance(600)
        for _ in range(5):
            await self.engine.tick()
        self.assertEqual([e["reason"] for e in self.events("schedule_skipped")], ["skipped_today"])
        await self.engine.command("plan_1", "undo_skip")
        self.assertEqual(self.events("session_start_requested"), [])

    async def test_due_while_manual_audio_is_active_logs_one_deferral(self):
        await self.configure(enabled=True)
        await self.engine.command("plan_1", "play")
        self.clock.advance(600)
        for _ in range(8):
            await self.engine.tick()
        self.assertEqual([e["reason"] for e in self.events("schedule_deferred")], ["another_session_active"])

    async def test_diagnostic_history_is_bounded_across_many_due_dates(self):
        for _ in range(1600):
            self.clock.advance(86400)
            self.clock.now = self.clock.now.replace(hour=18, minute=0)
            self.engine._log_schedule_candidates()
        self.assertLessEqual(len(self.engine._log_schedule_seen), 1024)
        self.assertLessEqual(len(self.engine._log_transitions), 1024)

    async def test_concurrent_stale_save_does_not_claim_another_requests_commit(self):
        first = self.engine.get_plan("plan_1")
        one, two = copy.deepcopy(first["config"]), copy.deepcopy(first["config"])
        one["name"], two["name"] = "PRIVATE FIRST EDIT", "PRIVATE STALE EDIT"
        await self.engine._lock.acquire()
        tasks = [asyncio.create_task(self.engine.save_plan("plan_1", config=config,
                    expected_revision=first["revision"])) for config in (one, two)]
        await asyncio.sleep(0)
        self.engine._lock.release()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        self.assertIsInstance(results[1], ValueError)
        self.assertEqual(len(self.events("plan_saved")), 1)
        self.assertEqual(self.events("plan_saved")[0]["outcome"], "saved")
        self.assertEqual(len(self.events("plan_save_failed")), 1)

    async def test_offline_transition_and_repeated_transport_errors_do_not_flood(self):
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        self.capture.events.clear()
        self.ma.current["available"] = False
        for _ in range(30):
            self.clock.advance(1)
            await self.engine.tick()
        self.assertEqual(len(self.events("player_unavailable")), 1)
        self.ma.current["available"] = True
        await self.engine.tick()
        self.assertEqual(len(self.events("player_reconnected")), 1)

        async def failing_queue(_):
            raise MAError("private failure at /private/family/audio.mp3 Bearer secret")
        self.ma.queue = failing_queue
        for _ in range(30):
            await self.engine.tick()
        self.assertEqual(len(self.events("engine_poll_failed")), 1)
        self.assertNotIn("/private/family", json.dumps(self.capture.events))
        self.assertNotIn("Bearer secret", json.dumps(self.capture.events))

    async def test_failed_start_has_terminal_outcome_without_inventing_playing(self):
        original_call = self.ma.call

        async def fail_start(command, args=None):
            if command == "player_queues/play_index":
                raise MAError("private library://track/secret /private/file.mp3")
            return await original_call(command, args)
        self.ma.call = fail_start
        with self.assertRaises(MAError):
            await self.engine.command("plan_1", "play")
        request, failure = self.events("session_start_requested")[-1], self.events("session_start_failed")[-1]
        self.assertEqual(request["session_id"], failure["session_id"])
        self.assertEqual(self.events("command_result")[-1]["outcome"], "failed")
        self.assertEqual(self.events("session_playing_confirmed"), [])
        self.assertEqual(self.events("track_started"), [])
        self.assertNotIn("secret", json.dumps(self.capture.events))

    async def test_queue_jump_records_gap_without_fabricated_heard_items(self):
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        self.clock.advance(31)
        self.ma.select(3, elapsed=1)
        await self.engine.tick()
        self.assertEqual([e["queue_index"] for e in self.events("track_started")], [0, 3])
        self.assertEqual([e["queue_index"] for e in self.events("track_ended")], [0])
        self.assertEqual(self.events("track_observation_gap")[-1]["unobserved_occurrences"], 2)

    async def test_save_logs_field_names_and_revision_without_private_values(self):
        state = self.engine.get_plan("plan_1")
        config = state["config"]
        config["name"] = "PRIVATE CHANGED CHILD NAME"
        config["days"]["wed"]["minutes"] = 17
        await self.engine.save_plan("plan_1", config=config)
        event = self.events("plan_saved")[-1]
        self.assertEqual(event["changed_fields"], ["days.wed.minutes", "name"])
        self.assertEqual(event["revision"], state["revision"]+1)
        self.assertNotIn("PRIVATE CHANGED", json.dumps(event))

    async def test_output_transfer_logs_old_stop_before_new_playing_with_same_session(self):
        self.ma = MultiPlayerMA()
        self.engine = self.make_engine()
        await self.configure(player_id="web-player")
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        original = self.engine.get_plan("plan_1")["session"]["id"]
        self.capture.events.clear()
        config = self.engine.get_plan("plan_1")["config"]
        config["player_id"] = "zeppelin"
        await self.engine.save_plan("plan_1", config=config)
        stopped = self.events("output_stopped_confirmed")[-1]
        playing = self.events("session_playing_confirmed")[-1]
        self.assertEqual(stopped["session_id"], original)
        self.assertEqual(playing["session_id"], original)
        self.assertLess(self.capture.events.index(stopped), self.capture.events.index(playing))
        self.assertEqual(stopped["player_id"], eventlog.opaque_id("web-player"))
        self.assertEqual(playing["player_id"], eventlog.opaque_id("zeppelin"))

    async def test_seek_logs_request_then_confirmation_and_volume_is_separate(self):
        await self.engine.command("plan_1", "play")
        await self.engine.tick()
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        await self.engine.seek("plan_1", 3, token)
        self.assertEqual(self.events("seek_result")[-1]["outcome"], "awaiting_player_confirmation")
        await self.engine.tick()
        self.assertEqual(self.events("seek_confirmed")[-1]["position_seconds"], 3)
        await self.engine.set_volume(27, "plan_1")
        self.assertEqual(self.events("volume_result")[-1]["volume_level"], 27)
        self.assertEqual(self.events("volume_result")[-1]["confirmation"], "ma_acknowledged")
