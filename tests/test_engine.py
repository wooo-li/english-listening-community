from __future__ import annotations

import copy
from datetime import datetime, timedelta
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
from pathlib import Path

from listening.engine import Engine, default_plan, item_matches_uri, next_start, validate_config
from listening.host_speaker import queue_owner
from listening.store import Store


TRACKS = [{"uri": "library://track/1", "name": "A", "duration": 10},
          {"uri": "library://track/2", "name": "B", "duration": 20}]


class FakeMA:
    async def announce(self, player_id, language, cue):
        self.announcements = getattr(self, "announcements", []) + [(player_id, language, cue)]

    def __init__(self):
        self.calls = []
        self.playlists = {"library://playlist/1": copy.deepcopy(TRACKS)}
        self.items = []
        self.current = {"available": True, "state": "idle", "current_item": None,
                        "elapsed_time": 0, "ended": False}
        self.serial = 0

    async def player(self, player_id):
        return {"available": self.current["available"]}

    async def playlist_tracks(self, uri):
        return copy.deepcopy(self.playlists.get(uri, []))

    async def queue(self, queue_id):
        return copy.deepcopy(self.current)

    async def queue_items(self, queue_id):
        return copy.deepcopy(self.items)

    async def call(self, command, args=None):
        self.calls.append((command, copy.deepcopy(args)))
        if command == "player_queues/clear":
            self.items = []
            self.current.update(current_item=None, state="idle", ended=False, elapsed_time=0)
        elif command == "player_queues/play_media":
            self.serial += 1
            self.items = [{"queue_item_id": f"{self.serial}-{i}", "media_item": {"uri": uri}}
                          for i, uri in enumerate(args["media"])]
            self.current["current_item"] = copy.deepcopy(self.items[0])
        elif command == "player_queues/play_index":
            self.select(args["index"], args.get("seek_position", 0))
        elif command == "player_queues/pause":
            self.current["state"] = "idle"  # Real Sendspin pause uses IDLE.
        elif command == "player_queues/seek":
            self.current.update(elapsed_time=args["position"], state="playing")

    def select(self, index, elapsed=0, state="playing", ended=False):
        self.current.update(current_item=copy.deepcopy(self.items[index]), elapsed_time=elapsed,
                            state=state, ended=ended)


class PlanTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name)/"plans.sqlite")
        self.ma = FakeMA()
        self.mono = 100.0
        self.engine = Engine(self.store, self.ma, "web-player", monotonic=lambda: self.mono)

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    async def configure(self, repeats=1, rounds=1):
        await self.engine.update_draft("plan_1", "playlist_uri", "library://playlist/1")
        await self.engine.update_draft("plan_1", "track_repeats", repeats)
        await self.engine.update_draft("plan_1", "group_rounds", rounds)
        await self.engine.save_plan("plan_1")

    async def test_new_item_rejects_previous_track_clock_but_charges_boundary(self):
        await self.configure()
        await self.engine.command("plan_1", "play")
        before = self.engine.get_plan("plan_1")["session"]["remaining_seconds"]
        self.mono += 9
        self.ma.select(0, elapsed=9)
        await self.engine.tick()
        self.mono += 1
        self.ma.select(1, elapsed=10)
        await self.engine.tick()
        plan = self.engine.get_plan("plan_1")
        self.assertEqual(plan["progress"]["track_index"], 1)
        self.assertEqual(plan["progress"]["position"], 0)
        self.assertEqual(before - plan["session"]["remaining_seconds"], 10)
        self.mono += 1
        self.ma.select(1, elapsed=1)
        await self.engine.tick()
        plan = self.engine.get_plan("plan_1")
        self.assertEqual(plan["progress"]["position"], 1)
        self.assertEqual(before - plan["session"]["remaining_seconds"], 11)

    async def test_legacy_cover_initialization_preserves_saved_plan(self):
        key = "plan:plan_3"
        legacy = self.store.get(key)
        legacy.pop("fallback_cover")
        legacy["config"].pop("cover_illustration")
        legacy["draft"].pop("cover_illustration")
        self.store.set(key, legacy)
        Engine(self.store, self.ma, "web-player")
        saved = self.store.get(key)
        for field in ("config", "draft", "progress"):
            self.assertEqual(saved[field], legacy[field])
        self.assertIn(saved["fallback_cover"], range(1, 33))

    async def test_plan_cover_persists_and_legacy_save_preserves_selection(self):
        plan = self.engine.get_plan("plan_3")
        fallback = plan["fallback_cover"]
        self.assertIn(fallback, range(1, 33))
        config = dict(plan["config"], cover_illustration=30)
        await self.engine.save_plan("plan_3", config=config)
        del config["cover_illustration"]
        await self.engine.save_plan("plan_3", config=config)
        restored = Engine(self.store, self.ma, "web-player").get_plan("plan_3")
        self.assertEqual(restored["fallback_cover"], fallback)
        self.assertEqual(restored["config"]["cover_illustration"], 30)
        self.assertEqual(restored["progress"], plan["progress"])
        for invalid in (-1, 33, True, "30"):
            with self.assertRaisesRegex(ValueError, "plan cover"):
                validate_config(dict(config, cover_illustration=invalid))

    async def test_defaults_never_enable_autoplay(self):
        self.assertEqual(len(self.engine.states()), 3)
        self.assertTrue(all(not p["config"]["enabled"] for p in self.engine.states()))
        await self.engine.tick()
        self.assertEqual(self.ma.calls, [])

    async def test_seven_days_are_independent_and_save_is_atomic(self):
        await self.engine.update_draft("plan_1", "days.tue.start", "17:35")
        await self.engine.update_draft("plan_1", "days.sun.minutes", 47)
        before = self.engine.get_plan("plan_1")
        self.assertEqual(before["config"]["days"]["tue"]["start"], "18:00")
        await self.engine.save_plan("plan_1")
        rules = self.engine.get_plan("plan_1")["config"]["days"]
        self.assertEqual(rules["tue"]["start"], "17:35")
        self.assertEqual(rules["mon"]["start"], "18:00")
        self.assertEqual(rules["sun"]["minutes"], 47)
        self.assertEqual(rules["sat"]["minutes"], 45)
        await self.engine.update_draft("plan_1", "days.fri.start", "99:00")
        with self.assertRaises(ValueError):
            await self.engine.save_plan("plan_1")
        self.assertEqual(self.engine.get_plan("plan_1")["config"]["days"], rules)

    async def test_repeats_preserve_duplicates_and_resume_seeks_atomically(self):
        await self.configure(repeats=2)
        state = self.engine._state("plan_1")
        state["progress"]["position"] = 4.9
        await self.engine.command("plan_1", "play")
        enqueue = next(args for command, args in self.ma.calls if command == "player_queues/play_media")
        self.assertEqual(enqueue["media"], ["library://track/1"]*2+["library://track/2"]*2)
        self.assertEqual(enqueue["option"], "add")
        start = next(args for command, args in self.ma.calls if command == "player_queues/play_index")
        self.assertEqual(start["seek_position"], 4)
        self.assertTrue(self.store.get("engine:active"))

    async def test_idle_pause_does_not_complete_or_increment(self):
        await self.configure(repeats=2, rounds=2)
        await self.engine.command("plan_1", "play")
        self.mono += 5
        self.ma.select(0, elapsed=5)
        await self.engine.tick()
        self.ma.select(0, elapsed=5, state="idle")
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 5)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["repeat_index"], 0)
        await self.engine.command("plan_1", "pause")
        after = self.engine.get_plan("plan_1")["progress"]
        self.assertFalse(after["completed"])
        self.assertEqual(after["round_index"], 0)
        self.assertEqual(after["position"], 5)

    async def test_confirmed_natural_transition_advances_occurrence(self):
        await self.configure(repeats=2)
        await self.engine.command("plan_1", "play")
        self.mono += 9.9
        self.ma.select(0, elapsed=9.9)
        await self.engine.tick()
        self.ma.select(1, elapsed=.2)
        self.mono += .5
        await self.engine.tick()
        progress = self.engine.get_plan("plan_1")["progress"]
        self.assertEqual(progress["track_index"], 0)
        self.assertEqual(progress["repeat_index"], 1)
        self.assertFalse(progress["completed"])

    async def test_subsecond_tracks_can_advance_before_first_poll(self):
        self.ma.playlists["library://playlist/1"] = [
            {"uri":"library://track/1","name":"Short word","duration":.4}]
        await self.configure(repeats=3)
        await self.engine.command("plan_1","play")
        self.ma.select(2, elapsed=.1)
        self.mono += .9
        await self.engine.tick()
        self.assertIsNotNone(self.engine._active)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["repeat_index"],2)

    async def test_stale_ma_elapsed_snapshot_does_not_look_like_manual_skip(self):
        await self.configure(repeats=2)
        await self.engine.command("plan_1","play")
        self.mono += 10
        self.ma.select(0,elapsed=7)
        self.ma.current["elapsed_time_last_updated"] = 1000
        with patch("listening.engine.time.time",return_value=1003):
            await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"],10)
        self.ma.select(1,elapsed=.1)
        self.ma.current.pop("elapsed_time_last_updated")
        await self.engine.tick()
        self.assertIsNotNone(self.engine._active)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["repeat_index"],1)

    async def test_external_skip_is_not_counted_as_a_completed_repeat(self):
        await self.configure(repeats=2)
        await self.engine.command("plan_1", "play")
        self.ma.select(0, elapsed=1)
        await self.engine.tick()
        self.ma.select(1, elapsed=0)
        await self.engine.tick()
        progress = self.engine.get_plan("plan_1")["progress"]
        self.assertEqual(progress["repeat_index"], 0)
        self.assertEqual(progress["position"], 1)
        self.assertIsNone(self.engine._active)
        self.assertEqual(self.ma.current["state"], "idle")

    async def test_foreign_queue_is_never_paused(self):
        await self.configure()
        await self.engine.command("plan_1", "play")
        self.ma.current["current_item"] = {"queue_item_id": "someone-elses-track"}
        calls = len(self.ma.calls)
        await self.engine.command("plan_1", "pause")
        self.assertFalse(any(command == "player_queues/pause" for command, _ in self.ma.calls[calls:]))

    async def test_ended_without_full_playback_is_not_completion(self):
        await self.configure()
        await self.engine.command("plan_1", "play")
        self.ma.select(0, elapsed=2)
        await self.engine.tick()
        self.ma.select(1, elapsed=0, state="idle", ended=True)
        await self.engine.tick()
        self.assertFalse(self.engine.get_plan("plan_1")["progress"]["completed"])

    async def test_last_round_completes_once_and_does_not_restart_daily(self):
        await self.configure()
        await self.engine.command("plan_1", "play")
        self.mono += 29.9
        self.ma.select(1, elapsed=19.9)
        await self.engine.tick()
        self.ma.select(1, elapsed=0, state="idle", ended=True)
        self.mono += .5
        await self.engine.tick()
        progress = self.engine.get_plan("plan_1")["progress"]
        self.assertTrue(progress["completed"])
        self.assertEqual(progress["round_index"], 1)
        calls = len(self.ma.calls)
        await self.engine.command("plan_1", "play")
        self.assertEqual(len(self.ma.calls), calls)

    async def test_schedule_change_preserves_saved_position(self):
        await self.configure()
        await self.engine.command("plan_1", "play")
        self.mono += 6.5
        self.ma.select(0, elapsed=6.5)
        await self.engine.command("plan_1", "pause")
        await self.engine.update_draft("plan_1", "days.mon.start", "16:15")
        await self.engine.save_plan("plan_1")
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 6.5)
        reloaded = Engine(self.store, self.ma, "web-player")
        self.assertEqual(reloaded.get_plan("plan_1")["progress"]["position"], 6.5)

    async def test_explicit_pause_inside_schedule_does_not_immediately_restart(self):
        await self.configure()
        await self.engine.update_draft("plan_1","enabled",True)
        await self.engine.save_plan("plan_1")
        now = datetime(2026,11,9,17,55,tzinfo=self.engine.timezone)
        self.engine._now = lambda: now
        await self.engine.command("plan_1","play")
        now = now.replace(hour=18,minute=5)
        await self.engine.command("plan_1","pause")
        calls = len(self.ma.calls)
        await self.engine.tick()
        self.assertIsNone(self.engine._active)
        self.assertEqual(len(self.ma.calls),calls)

    async def test_reset_inside_schedule_waits_for_next_occurrence(self):
        await self.configure()
        self.engine._state("plan_1")["config"]["enabled"] = True
        self.engine._now = lambda: datetime(2026,11,9,18,5,tzinfo=self.engine.timezone)
        await self.engine.command("plan_1","reset")
        await self.engine.tick()
        self.assertIsNone(self.engine._active)
        self.assertEqual(self.ma.calls,[])

    async def test_active_session_keeps_its_repeat_settings_when_plan_is_saved(self):
        await self.configure(repeats=2,rounds=3)
        await self.engine.command("plan_1","play")
        await self.engine.update_draft("plan_1","track_repeats",5)
        await self.engine.save_plan("plan_1")
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["config"]["track_repeats"],5)
        self.assertEqual(state["session_config"]["track_repeats"],2)
        await self.engine.command("plan_1","pause")
        self.assertEqual(self.engine.get_plan("plan_1")["session_config"]["track_repeats"],2)

    async def test_playlist_change_requires_confirmation(self):
        await self.configure()
        self.ma.playlists["library://playlist/2"] = copy.deepcopy(TRACKS)
        await self.engine.update_draft("plan_1", "playlist_uri", "library://playlist/2")
        with self.assertRaises(ValueError):
            await self.engine.save_plan("plan_1")
        self.assertEqual(self.engine.get_plan("plan_1")["config"]["playlist_uri"], "library://playlist/1")
        await self.engine.save_plan("plan_1", reset_playlist=True)
        self.assertEqual(self.engine.get_plan("plan_1")["config"]["playlist_uri"], "library://playlist/2")

    async def test_restart_stops_only_owned_previous_stream_without_autoplay(self):
        await self.configure()
        await self.engine.command("plan_1", "play")
        self.ma.select(0, elapsed=3)
        await self.engine.tick()
        reloaded = Engine(self.store, self.ma, "web-player")
        count = len(self.ma.calls)
        await reloaded.tick()
        commands = [c for c, _ in self.ma.calls[count:]]
        self.assertEqual(commands, ["player_queues/pause"])
        self.assertEqual(reloaded.get_plan("plan_1")["progress"]["position"], 3)
        self.assertIsNone(self.store.get("engine:active"))

    async def test_exhausted_actual_playtime_pauses_and_persists(self):
        await self.configure()
        await self.engine.command("plan_1", "play")
        self.mono += 4
        self.ma.select(0, elapsed=4)
        self.engine._state("plan_1")["session"]["remaining_seconds"] = 0
        await self.engine.tick()
        self.assertEqual(self.ma.current["state"], "idle")
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 4)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["session_remaining"], 0)

    async def test_plan_three_schedule_targets_saved_host_queue_without_a_browser(self):
        rows = [{"player_id": "host-queue", "output_protocols": [
            {"protocol_domain": "sendspin", "output_protocol_id": "native-key"}]}]
        host = queue_owner(rows, "native-key")
        self.ma.players = AsyncMock(return_value=[{"player_id": host, "available": True, "enabled": True}])
        now = datetime(2026, 11, 10, 8, 59, tzinfo=self.engine.timezone)
        self.engine._now = lambda: now
        config = self.engine.get_plan("plan_3")["config"].copy()
        config.update(enabled=True, playlist_uri="library://playlist/1", player_id=host)
        config["days"]["tue"]["start"] = "09:00"
        await self.engine.save_plan("plan_3", config=config)
        await self.engine.tick()
        self.assertFalse(self.ma.calls)
        now += timedelta(minutes=1)
        await self.engine.tick()
        targets = [args["queue_id"] for cmd, args in self.ma.calls if cmd == "player_queues/play_media"]
        self.assertEqual(targets, [host])
        self.assertEqual(self.engine.get_plan("plan_3")["session"]["kind"], "scheduled")

    async def test_today_schedule_uses_its_own_duration(self):
        await self.configure()
        config = self.engine._state("plan_1")["config"]
        now = datetime(2026, 11, 10, 17, 36, tzinfo=self.engine.timezone)  # Tuesday.
        self.engine._now = lambda: now
        config["enabled"] = True
        config["days"]["tue"].update(start="17:35", minutes=23)
        config["days"]["mon"].update(start="17:35", minutes=31)
        await self.engine.tick()
        session = self.engine.get_plan("plan_1")["session"]
        self.assertEqual(session["kind"], "scheduled")
        self.assertEqual(session["remaining_seconds"], 23*60)

    async def test_playlist_edits_wait_until_next_round(self):
        await self.configure(rounds=2)
        await self.engine.command("plan_1", "play")
        self.ma.select(0, elapsed=3)
        await self.engine.command("plan_1", "pause")
        self.ma.playlists["library://playlist/1"] = [{"uri": "library://track/99", "name": "New", "duration": 30}]
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.engine._active["entries"][0]["uri"], "library://track/1")
        self.mono += 26.9
        self.ma.select(1, elapsed=19.9)
        await self.engine.tick()
        self.ma.select(1, elapsed=0, state="idle", ended=True)
        self.mono += .5
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["round_index"], 1)
        self.assertEqual(self.engine._active["entries"][0]["uri"], "library://track/99")

    async def test_scheduled_start_does_not_interrupt_other_music(self):
        now = datetime(2026,11,9,17,55,tzinfo=self.engine.timezone)
        self.engine._now = lambda: now
        await self.configure()
        config = self.engine._state("plan_1")["config"]
        config["enabled"] = True
        now = now.replace(hour=18,minute=1)
        self.ma.current.update(state="playing", current_item={"queue_item_id": "external"})
        await self.engine.tick()
        self.assertEqual(self.ma.calls, [])
        self.assertIn("busy", self.engine.get_plan("plan_1")["error"])
        await self.engine.tick()
        self.assertEqual(self.ma.calls, [])

    async def test_long_playlist_loads_bounded_batches_without_losing_cursor(self):
        self.ma.playlists["library://playlist/1"] = [
            {"uri": f"library://track/{i}", "name": str(i), "duration": 1} for i in range(129)]
        await self.configure()
        await self.engine.command("plan_1", "play")
        self.assertEqual(len(self.engine._active["entries"]), 128)
        self.ma.select(127, elapsed=.9)
        self.mono += 130
        await self.engine.tick()
        self.ma.select(127, elapsed=0, state="idle", ended=True)
        self.mono += .5
        await self.engine.tick()
        self.assertEqual(len(self.engine._active["entries"]), 1)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["track_index"], 128)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["round_index"], 0)


class ListeningClock:
    def __init__(self, timezone):
        self.now = datetime(2026, 11, 9, 17, 50, tzinfo=timezone)
        self.mono = 100.0

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)
        self.mono += seconds


class ActualListeningTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from zoneinfo import ZoneInfo
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name)/"plans.sqlite")
        self.ma = FakeMA()
        self.ma.playlists["library://playlist/1"] = [
            {"uri": "library://track/1", "name": "Long lesson", "duration": 10000}]
        self.clock = ListeningClock(ZoneInfo("Asia/Singapore"))
        self.engine = self.make_engine()
        config = self.engine.get_plan("plan_1")["config"]
        config.update(playlist_uri="library://playlist/1", track_repeats=2, group_rounds=5)
        await self.engine.save_plan("plan_1", config=config)

    def make_engine(self):
        return Engine(self.store, self.ma, "web-player", now=lambda: self.clock.now,
                      monotonic=lambda: self.clock.mono)

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    async def change_config(self, **changes):
        config = self.engine.get_plan("plan_1")["config"]
        config.update(changes)
        return await self.engine.save_plan("plan_1", config=config)

    async def listen(self, seconds):
        self.clock.advance(seconds)
        self.ma.current["elapsed_time"] += seconds
        await self.engine.tick()

    async def test_history_groups_sessions_by_origin_across_plans_and_survives_restart(self):
        await self.change_config(enabled=True)
        self.clock.now = self.clock.now.replace(hour=18, minute=0)
        await self.engine.tick()
        await self.listen(65)
        await self.engine.command("plan_1", "pause")
        config = self.engine.get_plan("plan_2")["config"]
        config.update(playlist_uri="library://playlist/1", manual_time_mode="shared")
        await self.engine.save_plan("plan_2", config=config)
        await self.engine.command("plan_2", "play")
        await self.listen(32)
        await self.engine.command("plan_2", "pause")
        await self.engine.command("plan_2", "reset")
        await self.engine.close()
        self.clock.advance(24 * 3600)
        history = self.make_engine().listening_history()
        self.assertEqual(len(history["days"]), 12)
        self.assertEqual(history["days"][-2], {"date":"2026-11-09", "scheduled":65, "manual":32})
        self.assertEqual(history["by_plan"]["2026-11-09"], [
            {"plan_id": "plan_1", "scheduled": 65, "manual": 0},
            {"plan_id": "plan_2", "scheduled": 0, "manual": 32},
        ])
        self.assertEqual(history["days"][-1], {"date":"2026-11-10", "scheduled":0, "manual":0})
        self.assertIsNone(history["days"][-3]["manual"])
        self.clock.advance(15 * 24 * 3600)
        self.assertEqual(self.engine.listening_history("2026-11-10")["days"], history["days"])
        self.assertEqual(self.engine.listening_history("2026-11-10")["by_plan"], history["by_plan"])

    async def test_pause_freezes_timer_beyond_former_deadline(self):
        self.clock.now = self.clock.now.replace(hour=18, minute=0)
        await self.engine.command("plan_1", "play")
        await self.listen(600)
        await self.engine.command("plan_1", "pause")
        self.assertAlmostEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1200)
        self.clock.advance(1200)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.clock.now.minute, 30)
        await self.listen(1200)
        state = self.engine.get_plan("plan_1")
        self.assertEqual(self.clock.now.minute, 50)
        self.assertEqual(state["playback_state"], "Session ended")
        self.assertEqual(state["session"]["remaining_seconds"], 0)
        self.assertEqual(state["progress"]["position"], 1800)

    async def test_buffering_and_paused_time_are_not_charged(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        self.ma.current["state"] = "buffering"
        self.clock.advance(90)
        await self.engine.tick()
        self.assertIsNotNone(self.engine._active)
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1790)
        self.ma.current["state"] = "playing"
        await self.listen(5)
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1785)

    async def test_playing_position_corrections_cannot_bill_the_same_audio_twice(self):
        self.ma.playlists["library://playlist/1"] = [
            {"uri": "library://track/1", "name": "Short lesson", "duration": 10}]
        await self.change_config(manual_time_mode="shared", track_repeats=1, group_rounds=1)
        # Effective positions from two real MA timestamp corrections: a fresh
        # Playing report lagged behind our previous extrapolated snapshot.
        for previous, corrected in ((5.1152777671813965, 4.7435112560272215),
                                    (4.8913962841033936, 4.50608748878479)):
            with self.subTest(previous=previous, corrected=corrected):
                await self.engine.command("plan_1", "reset")
                before = self.engine.get_plan("plan_1")["daily"]["played_seconds"]
                await self.engine.command("plan_1", "play")
                self.clock.advance(previous)
                self.ma.select(0, elapsed=previous)
                await self.engine.tick()
                self.clock.advance(.25)
                self.ma.select(0, elapsed=corrected)
                await self.engine.tick()
                corrected_anchor = self.engine._active["account_position"]
                # Let this same occurrence reach EOF without any explicit seek.
                self.clock.advance(10-corrected)
                self.ma.select(0, elapsed=10)
                await self.engine.tick()
                self.clock.advance(.2)
                self.ma.select(0, elapsed=0, state="idle", ended=True)
                await self.engine.tick()
                after = self.engine.get_plan("plan_1")
                self.assertTrue(after["progress"]["completed"])
                self.assertAlmostEqual(after["daily"]["played_seconds"]-before, 10)
                self.assertEqual(corrected_anchor, previous)

    async def test_separate_manual_sessions_do_not_consume_scheduled_time(self):
        await self.engine.command("plan_1", "play")
        await self.listen(1800)
        first = self.engine.get_plan("plan_1")
        self.assertEqual(first["daily"]["played_seconds"], 0)
        self.assertEqual(first["daily"]["remaining_seconds"], 1800)
        await self.engine.command("plan_1", "play")
        second = self.engine.get_plan("plan_1")
        self.assertEqual(second["session"]["remaining_seconds"], 1800)
        self.assertEqual(second["progress"]["position"], 1800)
        self.assertEqual(second["session"]["kind"], "manual")
        self.assertFalse(any(command == "players/cmd/volume_set" for command, _ in self.ma.calls))

    async def test_repeated_play_cannot_allocate_another_session(self):
        await self.engine.command("plan_1", "play")
        await self.listen(11)
        count = len(self.ma.calls)
        await self.engine.command("plan_1", "play")
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1789)

    async def test_shared_manual_play_counts_once_towards_daily_target(self):
        await self.change_config(manual_time_mode="shared", enabled=True)
        await self.engine.command("plan_1", "play")
        await self.listen(600)
        await self.engine.command("plan_1", "pause")
        self.clock.advance(1200)
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1200)
        await self.listen(1200)
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["daily"]["played_seconds"], 1800)
        self.assertEqual(state["daily"]["remaining_seconds"], 0)
        self.assertEqual(state["playback_state"], "Session ended")
        count = len(self.ma.calls)
        await self.engine.command("plan_1", "play")
        self.assertEqual(len(self.ma.calls), count)

    async def test_resume_keeps_configuration_and_mode_saved_before_pause(self):
        await self.engine.command("plan_1", "play")
        await self.listen(600)
        await self.engine.command("plan_1", "pause")
        config = self.engine.get_plan("plan_1")["config"]
        config.update(manual_time_mode="shared", track_repeats=4)
        config["days"]["mon"]["minutes"] = 45
        await self.engine.save_plan("plan_1", config=config)
        self.clock.advance(1200)
        await self.engine.command("plan_1", "play")
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["session"]["allocated_seconds"], 1800)
        self.assertEqual(state["session"]["remaining_seconds"], 1200)
        self.assertEqual(state["session_config"]["track_repeats"], 2)
        self.assertFalse(state["session"]["shared"])
        await self.listen(1200)
        await self.engine.command("plan_1", "play")
        state = self.engine.get_plan("plan_1")
        self.assertTrue(state["session"]["shared"])
        self.assertEqual(state["session"]["remaining_seconds"], 2700)
        self.assertEqual(state["session_config"]["track_repeats"], 4)

    async def test_midnight_ends_session_and_preserves_learning_cursor(self):
        self.clock.now = self.clock.now.replace(hour=23, minute=50)
        await self.engine.command("plan_1", "play")
        await self.listen(600)
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["playback_state"], "Session ended")
        self.assertEqual(state["session"]["remaining_seconds"], 0)
        self.assertEqual(state["progress"]["position"], 600)
        self.assertEqual(self.ma.current["state"], "idle")
        days = self.engine.listening_history()["days"]
        self.assertEqual((days[-2]["manual"], days[-1]["manual"]), (600, 0))
        self.assertEqual(state["daily"]["date"], "2026-11-10")
        self.assertEqual(state["daily"]["played_seconds"], 0)
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1800)

    async def test_restart_keeps_time_and_never_autoplays(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        original = self.engine.get_plan("plan_1")["session"]["remaining_seconds"]
        self.clock.advance(50)
        reloaded = self.make_engine()
        count = len(self.ma.calls)
        await reloaded.tick()
        self.assertEqual([c for c, _ in self.ma.calls[count:]], ["player_queues/pause"])
        self.assertEqual(reloaded.get_plan("plan_1")["session"]["remaining_seconds"], original)
        self.assertEqual(reloaded.get_plan("plan_1")["playback_state"], "Paused")
        await reloaded.command("plan_1", "play")
        self.assertEqual(reloaded.get_plan("plan_1")["session"]["remaining_seconds"], original)

    async def test_skip_undo_preserve_time_and_only_restore_paused_actions(self):
        await self.change_config(enabled=True)
        self.clock.now = self.clock.now.replace(hour=18, minute=0)
        await self.engine.tick()
        await self.listen(10)
        await self.engine.command("plan_1", "skip_today")
        skipped = self.engine.get_plan("plan_1")
        self.assertEqual(skipped["actions"], ["undo_skip"])
        with self.assertRaises(ValueError):
            await self.engine.command("plan_1", "play")
        count = len(self.ma.calls)
        await self.engine.command("plan_1", "undo_skip")
        await self.engine.tick()
        restored = self.engine.get_plan("plan_1")
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(restored["actions"], ["play", "skip_today"])
        self.assertEqual(restored["playback_state"], "Paused")
        self.assertEqual(restored["session"]["remaining_seconds"], skipped["session"]["remaining_seconds"])

    async def test_manual_collision_defers_schedule_until_natural_finish(self):
        await self.change_config(enabled=True)
        self.clock.now = self.clock.now.replace(hour=17, minute=55)
        await self.engine.command("plan_1", "play")
        await self.listen(600)
        state = self.engine.get_plan("plan_1")
        self.assertTrue(state["daily"]["scheduled_pending"])
        self.assertEqual(state["session"]["kind"], "manual")
        enqueues = sum(c == "player_queues/play_media" for c, _ in self.ma.calls)
        self.assertEqual(enqueues, 1)
        await self.listen(1200)
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["session"]["kind"], "scheduled")
        self.assertEqual(state["session"]["remaining_seconds"], 1800)
        self.assertEqual(state["progress"]["position"], 1800)

    async def test_pause_cancels_pending_auto_without_losing_manual_session(self):
        await self.change_config(enabled=True)
        self.clock.now = self.clock.now.replace(hour=17, minute=55)
        await self.engine.command("plan_1", "play")
        await self.listen(600)
        await self.engine.command("plan_1", "pause")
        count = len(self.ma.calls)
        self.clock.advance(600)
        await self.engine.tick()
        self.assertEqual(len(self.ma.calls), count)
        self.assertFalse(self.engine.get_plan("plan_1")["daily"]["scheduled_pending"])
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")

    async def test_atomic_save_reset_and_revision_conflict(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        await self.engine.command("plan_1", "pause")
        before = self.engine.get_plan("plan_1")
        config = copy.deepcopy(before["config"])
        config["name"] = "New name"
        await self.engine.update_draft("plan_1", "name", "Imported draft")
        with self.assertRaises(ValueError):
            await self.engine.save_plan("plan_1", config=config, expected_revision=before["revision"])
        self.assertEqual(self.engine.get_plan("plan_1")["config"], before["config"])
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 10)
        revision = self.engine.get_plan("plan_1")["revision"]
        await self.engine.save_plan("plan_1", config=config, expected_revision=revision)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 10)
        await self.engine.save_plan("plan_1", config=config, reset_progress=True)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 0)
        self.assertIsNone(self.engine.get_plan("plan_1")["session"])

    async def test_legacy_pending_draft_does_not_block_saved_plan_playback(self):
        await self.engine.update_draft("plan_1", "name", "Unsaved import")
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Playing")
        self.assertNotEqual(self.engine.get_plan("plan_1")["session_config"]["name"], "Unsaved import")

    async def test_legacy_volume_is_migrated_without_touching_player(self):
        state = self.engine._state("plan_1")
        state["config"]["volume"] = state["draft"]["volume"] = 15
        state["progress"]["position"] = 123
        self.engine._save(state)
        reloaded = self.make_engine()
        self.assertNotIn("volume", reloaded.get_plan("plan_1")["config"])
        self.assertEqual(reloaded.get_plan("plan_1")["config"]["manual_time_mode"], "separate")
        await reloaded.command("plan_1", "play")
        self.assertEqual(reloaded.get_plan("plan_1")["progress"]["position"], 123)
        self.assertFalse(any(c == "players/cmd/volume_set" for c, _ in self.ma.calls))

    async def test_failed_start_does_not_leave_invalid_resumable_session(self):
        from listening.ma import MAError
        with self.assertRaises(ValueError):
            await self.engine.command("plan_2", "play")
        self.assertIsNone(self.engine.get_plan("plan_2")["session"])
        await self.change_config(manual_time_mode="shared")
        self.ma.current["available"] = False
        with self.assertRaises(MAError):
            await self.engine.command("plan_1", "play")
        self.assertIsNone(self.engine.get_plan("plan_1")["session"])
        self.assertFalse(self.engine.get_plan("plan_1")["daily"]["initialized"])
        config = self.engine.get_plan("plan_1")["config"]
        config["days"]["mon"]["minutes"] = 45
        await self.engine.save_plan("plan_1", config=config)
        self.ma.current["available"] = True
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 2700)

    async def test_inactive_skip_and_undo_do_not_suppress_another_plan(self):
        await self.change_config(enabled=True)
        self.clock.now = self.clock.now.replace(hour=17, minute=55)
        await self.engine.command("plan_1", "play")
        await self.listen(600)
        self.assertTrue(self.engine.get_plan("plan_1")["daily"]["scheduled_pending"])
        config = self.engine.get_plan("plan_2")["config"]
        config["playlist_uri"] = "library://playlist/1"
        await self.engine.save_plan("plan_2", config=config)
        await self.engine.command("plan_2", "skip_today")
        await self.engine.command("plan_2", "undo_skip")
        self.assertIsNone(self.engine._automatic_hold)
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Playing")
        await self.listen(1200)
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["kind"], "scheduled")

    async def test_legacy_paused_plan_does_not_take_another_plans_configuration(self):
        other = self.engine._state("plan_2")
        other["config"]["track_repeats"] = 5
        other["progress"].update(session_date=self.clock.now.date().isoformat(), session_remaining=900)
        self.engine._save(other)
        self.store.set("engine:active", {"plan_id": "plan_1", "config": self.engine.get_plan("plan_1")["config"], "identifiers": []})
        reloaded = self.make_engine()
        self.assertEqual(reloaded.get_plan("plan_2")["session_config"]["track_repeats"], 5)

    async def test_failed_target_play_does_not_pause_current_valid_plan(self):
        from listening.ma import MAError
        await self.engine.command("plan_1", "play")
        count = len(self.ma.calls)
        with self.assertRaises(ValueError):
            await self.engine.command("plan_2", "play")
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Playing")
        config = self.engine.get_plan("plan_2")["config"]
        config["playlist_uri"] = "library://playlist/1"
        await self.engine.save_plan("plan_2", config=config)
        self.ma.current["available"] = False
        with self.assertRaises(MAError):
            await self.engine.command("plan_2", "play")
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Playing")
        self.assertFalse(any(c == "player_queues/pause" for c, _ in self.ma.calls[count:]))

    async def test_graceful_close_cannot_start_pending_schedule_on_restart(self):
        await self.change_config(enabled=True)
        self.clock.now = self.clock.now.replace(hour=17, minute=55)
        await self.engine.command("plan_1", "play")
        await self.listen(600)
        self.assertTrue(self.engine.get_plan("plan_1")["daily"]["scheduled_pending"])
        await self.engine.close()
        reloaded = self.make_engine()
        count = len(self.ma.calls)
        await reloaded.tick()
        state = reloaded.get_plan("plan_1")
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(state["playback_state"], "Paused")
        self.assertEqual(state["session"]["kind"], "manual")
        self.assertEqual(state["session"]["remaining_seconds"], 1200)

    async def test_coarse_position_reports_do_not_lose_listening_seconds(self):
        await self.engine.command("plan_1", "play")
        for second in range(1, 11):
            self.clock.advance(1)
            if second % 2 == 0:
                self.ma.current["elapsed_time"] = second
            await self.engine.tick()
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["progress"]["position"], 10)
        self.assertEqual(state["session"]["remaining_seconds"], 1790)

    async def test_buffered_natural_transition_is_not_an_external_skip(self):
        self.ma.playlists["library://playlist/1"] = copy.deepcopy(TRACKS)
        await self.engine.command("plan_1", "play")
        self.clock.advance(8)
        self.ma.select(0, elapsed=8)
        await self.engine.tick()
        self.clock.advance(1)
        self.ma.current["state"] = "buffering"
        await self.engine.tick()
        self.clock.advance(3)
        self.ma.select(1, elapsed=1)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Playing")
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["repeat_index"], 1)

    async def test_unavailable_stale_playing_report_freezes_and_reanchors_time(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        self.ma.current.update(available=False, elapsed_time_last_updated=1000)
        count = len(self.ma.calls)
        for stamp in (1100, 1200):
            self.clock.advance(100)
            with patch("listening.engine.time.time", return_value=stamp):
                await self.engine.tick()
            state = self.engine.get_plan("plan_1")
            self.assertEqual(state["session"]["remaining_seconds"], 1790)
            self.assertEqual(state["progress"]["position"], 10)
            self.assertIn("unavailable", state["error"])
            self.assertIsNotNone(self.engine._active)
        self.assertEqual(len(self.ma.calls), count)
        self.ma.current["available"] = True
        for stamp in (1201, 1202):
            self.clock.advance(1)
            with patch("listening.engine.time.time", return_value=stamp):
                await self.engine.tick()
            self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1790)
            self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 10)
        self.ma.current.update(elapsed_time=12, elapsed_time_last_updated=1203)
        self.clock.advance(1)
        with patch("listening.engine.time.time", return_value=1203):
            await self.engine.tick()
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["session"]["remaining_seconds"], 1788)
        self.assertEqual(state["progress"]["position"], 12)
        self.assertEqual(state["error"], "")

    async def test_unavailable_queue_advancement_does_not_invent_completed_plays(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        self.ma.current["available"] = False
        self.clock.advance(100)
        await self.engine.tick()
        self.ma.select(1, elapsed=3)
        self.ma.current["available"] = True
        self.clock.advance(1)
        await self.engine.tick()
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["playback_state"], "Paused")
        self.assertEqual(state["progress"]["repeat_index"], 0)
        self.assertEqual(state["progress"]["position"], 10)
        self.assertEqual(state["session"]["remaining_seconds"], 1790)

    async def test_restart_waits_for_unavailable_receiver_without_stale_seek(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        self.ma.current.update(available=False, elapsed_time_last_updated=1000)
        reloaded = self.make_engine()
        count = len(self.ma.calls)
        self.clock.advance(100)
        with patch("listening.engine.time.time", return_value=1100):
            await reloaded.tick()
        state = reloaded.get_plan("plan_1")
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(state["session"]["remaining_seconds"], 1790)
        self.assertEqual(state["progress"]["position"], 10)
        self.assertIn("unavailable", state["error"])
        self.ma.current["available"] = True
        self.clock.advance(1)
        with patch("listening.engine.time.time", return_value=1101):
            await reloaded.tick()
        self.assertEqual(reloaded.get_plan("plan_1")["playback_state"], "Paused")
        self.assertEqual(reloaded.get_plan("plan_1")["progress"]["position"], 10)

    async def test_paused_seek_only_updates_bookmark_and_preserves_session(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        await self.engine.command("plan_1", "pause")
        before = self.engine.get_plan("plan_1")
        count = len(self.ma.calls)
        after = await self.engine.seek("plan_1", 135, before["seek"]["track_token"])
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(after["playback_state"], "Paused")
        self.assertEqual(after["progress"]["position"], 135)
        self.assertEqual(after["daily"], before["daily"])
        self.assertEqual(after["session"], before["session"])
        self.assertEqual(after["config"], before["config"])
        self.assertEqual(after["revision"], before["revision"])
        self.assertEqual(after["seek"]["track_token"], before["seek"]["track_token"])
        self.assertEqual(after["progress"]["repeat_index"], before["progress"]["repeat_index"])
        self.assertEqual(after["progress"]["round_index"], before["progress"]["round_index"])

    async def test_seek_bookmark_survives_restart_and_overrides_restart_track_once(self):
        await self.change_config(resume="restart_track")
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        await self.engine.command("plan_1", "pause")
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        await self.engine.seek("plan_1", 135, token)
        reloaded = self.make_engine()
        self.assertEqual(reloaded.get_plan("plan_1")["seek"]["track_token"], token)
        await reloaded.command("plan_1", "play")
        self.assertEqual(self.ma.current["elapsed_time"], 135)
        await reloaded.command("plan_1", "pause")
        await reloaded.command("plan_1", "play")
        self.assertEqual(self.ma.current["elapsed_time"], 0)

    async def test_choose_track_both_directions_only_counts_real_scheduled_seconds(self):
        from listening.estimate import listening_estimate
        tracks = self.ma.playlists["library://playlist/1"]
        tracks[:] = [dict(uri=f"library://track/{i}", name=f"Story {i}", duration=420) for i in range(4)]
        await self.change_config(enabled=True, track_repeats=2, group_rounds=1)
        self.clock.now = self.clock.now.replace(hour=18, minute=0)
        await self.engine.tick()
        state = self.engine._state("plan_1")
        def estimate():
            return listening_estimate(state["config"], state, tracks, self.clock.now)
        initial = await self.engine.plan_tracks("plan_1")
        self.assertEqual(initial["current"], 0)
        self.assertEqual(initial["tracks"][3], {"name": "Story 3", "duration": 420})
        self.assertEqual(estimate()["date"], "2026-11-10")
        session = state["session"]["id"]
        self.clock.advance(12)
        self.ma.select(0, elapsed=12)
        last = await self.engine.select_track("plan_1", initial["track_token"], 3)
        self.assertEqual(last["session"]["id"], session)
        self.assertEqual(last["progress"]["position"], 0)
        self.assertEqual(last["progress"]["track_name"], "Story 3")
        self.assertEqual(last["playback_state"], "Playing")
        self.assertEqual(last["daily"]["remaining_seconds"], 1788)
        self.assertEqual(estimate()["date"], "2026-11-09")
        self.assertEqual(estimate()["done"], 2520)
        await self.listen(4)
        menu = await self.engine.plan_tracks("plan_1")
        back = await self.engine.select_track("plan_1", menu["track_token"], 0)
        self.assertEqual(back["progress"]["repeat_index"], 0)
        self.assertEqual(back["progress"]["round_index"], 0)
        self.assertEqual(estimate()["done"], 0)
        self.assertEqual(back["session"]["remaining_seconds"], 1784)
        self.assertEqual(self.engine.listening_history()["days"][-1]["scheduled"], 16)
        with self.assertRaisesRegex(ValueError, "changed"):
            await self.engine.select_track("plan_1", initial["track_token"], 3)

    async def test_choose_track_paused_uses_frozen_list_and_survives_reload(self):
        tracks = self.ma.playlists["library://playlist/1"]
        tracks.extend([TRACKS[1], dict(TRACKS[1], name="Second copy")])
        await self.engine.command("plan_1", "play")
        await self.listen(12)
        paused = await self.engine.command("plan_1", "pause")
        tracks.reverse()
        calls = list(self.ma.calls)
        menu = await self.engine.plan_tracks("plan_1")
        self.assertEqual([t["name"] for t in menu["tracks"]], ["Long lesson", "B", "Second copy"])
        token = menu["track_token"]
        for index in (-1, 3, True, 1.0, "1", None):
            with self.assertRaises(ValueError):
                await self.engine.select_track("plan_1", token, index)
        chosen = await self.engine.select_track("plan_1", token, 2)
        self.assertEqual(self.ma.calls, calls)
        self.assertEqual(chosen["session"], paused["session"])
        self.assertEqual(chosen["daily"], paused["daily"])
        self.assertEqual(chosen["playback_state"], "Paused")
        self.assertEqual(chosen["progress"]["position"], 0)
        self.assertEqual(chosen["progress"]["track_name"], "Second copy")
        with self.assertRaisesRegex(ValueError, "changed"):
            await self.engine.select_track("plan_1", token, 1)
        reloaded = self.make_engine()
        self.assertEqual(reloaded.get_plan("plan_1")["progress"]["track_index"], 2)
        await reloaded.command("plan_1", "play")
        self.assertEqual(self.ma.current["elapsed_time"], 0)
        self.assertEqual(reloaded.get_plan("plan_1")["session"]["remaining_seconds"],
                         paused["session"]["remaining_seconds"])

    async def test_choose_start_before_play_and_reject_stale_order(self):
        tracks = self.ma.playlists["library://playlist/1"]
        tracks.extend(TRACKS)
        menu = await self.engine.plan_tracks("plan_1")
        self.assertIsNone(menu["current"])
        tracks.reverse()
        with self.assertRaisesRegex(ValueError, "changed"):
            await self.engine.select_track("plan_1", menu["track_token"], 1)
        menu = await self.engine.plan_tracks("plan_1")
        view = await self.engine.select_track("plan_1", menu["track_token"], 1)
        self.assertEqual(view["playback_state"], "Ready")
        self.assertIsNone(view.get("session"))
        self.assertEqual(view["progress"]["track_name"], "A")
        self.assertEqual(self.ma.current["state"], "idle")
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["track_index"], 1)

    async def test_choose_track_rejects_yesterdays_list_without_changing_history(self):
        self.ma.playlists["library://playlist/1"].append(TRACKS[1])
        await self.engine.command("plan_1", "play")
        await self.listen(12)
        await self.engine.command("plan_1", "pause")
        menu = await self.engine.plan_tracks("plan_1")
        self.clock.advance(86400)
        with self.assertRaisesRegex(ValueError, "changed"):
            await self.engine.select_track("plan_1", menu["track_token"], 1)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["track_index"], 0)
        days = self.engine.listening_history()["days"]
        self.assertEqual((days[-2]["manual"], days[-1]["manual"]), (12, 0))

    async def test_choose_track_restart_failure_preserves_target_and_time_for_resume(self):
        self.ma.playlists["library://playlist/1"].extend(TRACKS)
        await self.engine.command("plan_1", "play")
        await self.listen(12)
        menu = await self.engine.plan_tracks("plan_1")
        remaining = self.engine.get_plan("plan_1")["session"]["remaining_seconds"]
        with patch.object(self.engine.playback, "prepare", AsyncMock(side_effect=ValueError("failed"))):
            with self.assertRaisesRegex(ValueError, "failed"):
                await self.engine.select_track("plan_1", menu["track_token"], 2)
        paused = self.engine.get_plan("plan_1")
        self.assertEqual(paused["playback_state"], "Paused")
        self.assertEqual(paused["progress"]["track_index"], 2)
        self.assertEqual(paused["session"]["remaining_seconds"], remaining)
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["track_name"], "B")
        self.assertEqual(self.engine.listening_history()["days"][-1]["manual"], 12)

    async def test_choose_track_rejects_changed_output_without_pausing_it(self):
        self.ma.playlists["library://playlist/1"].append(TRACKS[1])
        await self.engine.command("plan_1", "play")
        menu = await self.engine.plan_tracks("plan_1")
        self.ma.current["current_item"]["queue_item_id"] = "outside"
        calls = list(self.ma.calls)
        with self.assertRaisesRegex(ValueError, "changed"):
            await self.engine.select_track("plan_1", menu["track_token"], 1)
        self.assertEqual(calls, self.ma.calls)

    async def test_skip_track_charges_only_elapsed_audio_and_updates_finish_date(self):
        from listening.estimate import listening_estimate
        tracks = self.ma.playlists["library://playlist/1"]
        tracks[0]["duration"] = 300
        tracks.append(dict(TRACKS[1], duration=1600))
        await self.change_config(enabled=True, track_repeats=1, group_rounds=1)
        self.clock.now = self.clock.now.replace(hour=18, minute=0)
        await self.engine.tick()
        state = self.engine._state("plan_1")
        def finish():
            return listening_estimate(state["config"], state, tracks, self.clock.now)["date"]
        self.assertEqual(finish(), "2026-11-10")
        before = self.engine.get_plan("plan_1")
        self.clock.advance(12)
        self.ma.select(0, elapsed=12)  # Includes real time since the last poll.
        result = await self.engine.skip_track("plan_1", before["seek"]["track_token"])
        self.assertEqual(result["playback_state"], "Playing")
        self.assertEqual(result["progress"]["position"], 0)
        self.assertEqual(result["progress"]["track_name"], "B")
        self.assertEqual(result["session"]["id"], before["session"]["id"])
        self.assertEqual(result["session"]["remaining_seconds"], 1788)
        self.assertEqual(result["daily"]["played_seconds"], 12)
        self.assertEqual(finish(), "2026-11-09")
        self.assertNotIn("skip_track", result["actions"])
        await self.listen(5)
        await self.engine.command("plan_1", "pause")
        self.assertEqual(self.engine.listening_history()["days"][-1],
                         {"date": "2026-11-09", "scheduled": 17, "manual": 0})

    async def test_skip_track_paused_persists_pinned_order_and_skips_repeats(self):
        tracks = self.ma.playlists["library://playlist/1"]
        tracks.append(TRACKS[1])
        await self.engine.command("plan_1", "play")
        await self.listen(12)
        paused = await self.engine.command("plan_1", "pause")
        token = paused["seek"]["track_token"]
        tracks.reverse()
        calls = list(self.ma.calls)
        result = await self.engine.skip_track("plan_1", token)
        self.assertEqual(self.ma.calls, calls)
        self.assertEqual(result["session"], paused["session"])
        self.assertEqual(result["daily"], paused["daily"])
        self.assertEqual(result["playback_state"], "Paused")
        self.assertEqual(result["progress"]["track_name"], "B")
        self.assertEqual(result["progress"]["repeat_index"], 0)
        self.assertEqual(result["progress"]["position"], 0)
        with self.assertRaisesRegex(ValueError, "Playback changed"):
            await self.engine.skip_track("plan_1", token)
        await self.engine.close()
        self.engine = self.make_engine()
        await self.engine.command("plan_1", "play")
        self.assertEqual(self.ma.items[0]["media_item"]["uri"], TRACKS[1]["uri"])
        await self.listen(3)
        await self.engine.command("plan_1", "pause")
        self.assertEqual(self.engine.listening_history()["days"][-1]["manual"], 15)

    async def test_skip_track_new_round_refreshes_snapshot_and_rejects_stale_day(self):
        tracks = self.ma.playlists["library://playlist/1"]
        tracks.append(TRACKS[1])
        await self.engine.command("plan_1", "play")
        paused = await self.engine.command("plan_1", "pause")
        second = await self.engine.skip_track("plan_1", paused["seek"]["track_token"])
        tracks[0] = dict(TRACKS[0], name="New first track")
        result = await self.engine.skip_track("plan_1", second["seek"]["track_token"])
        self.assertEqual(result["progress"]["round_index"], 1)
        self.assertEqual(result["progress"]["track_name"], "New first track")
        self.clock.advance(86400)
        with self.assertRaises(ValueError):
            await self.engine.skip_track("plan_1", result["seek"]["track_token"])
        self.assertEqual(self.engine.get_plan("plan_1")["daily"]["played_seconds"], 0)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["track_index"], 0)

    async def test_skip_track_queue_preparation_crosses_midnight_without_starting(self):
        self.clock.now = self.clock.now.replace(hour=23, minute=59, second=44)
        self.ma.playlists["library://playlist/1"].append(TRACKS[1])
        await self.engine.command("plan_1", "play")
        await self.listen(12)
        old = self.engine.get_plan("plan_1")
        prepare = self.engine.playback.prepare

        async def slow_prepare(*args):
            self.clock.advance(6)
            return await prepare(*args)

        with patch.object(self.engine.playback, "prepare", slow_prepare):
            with self.assertRaisesRegex(ValueError, "session has ended"):
                await self.engine.skip_track("plan_1", old["seek"]["track_token"])
        self.assertEqual(sum(cmd == "player_queues/play_index" for cmd, _ in self.ma.calls), 1)
        days = self.engine.listening_history()["days"]
        self.assertEqual((days[-2]["manual"], days[-1]["manual"]), (12, 0))
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Session ended")

    async def test_skip_track_failed_queue_load_can_resume_without_skipping_twice(self):
        self.ma.playlists["library://playlist/1"].append(TRACKS[1])
        await self.engine.command("plan_1", "play")
        await self.listen(12)
        old = self.engine.get_plan("plan_1")
        with patch.object(self.engine.playback, "prepare", AsyncMock(side_effect=ValueError("failed"))):
            with self.assertRaisesRegex(ValueError, "failed"):
                await self.engine.skip_track("plan_1", old["seek"]["track_token"])
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")
        await self.engine.command("plan_1", "play")
        result = self.engine.get_plan("plan_1")
        self.assertEqual(result["progress"]["track_index"], 1)
        self.assertEqual(result["session"]["remaining_seconds"], old["session"]["remaining_seconds"])

    async def test_skip_track_refuses_changed_queue_or_single_track(self):
        await self.engine.command("plan_1", "play")
        before = self.engine.get_plan("plan_1")
        self.assertNotIn("skip_track", before["actions"])
        with self.assertRaises(ValueError):
            await self.engine.skip_track("plan_1", before["seek"]["track_token"])
        await self.engine.command("plan_1", "reset")
        self.ma.playlists["library://playlist/1"].append(TRACKS[1])
        await self.engine.command("plan_1", "play")
        stale = self.engine.get_plan("plan_1")
        self.assertIn("skip_track", stale["actions"])
        self.ma.select(1)
        calls = list(self.ma.calls)
        with self.assertRaisesRegex(ValueError, "Playback changed"):
            await self.engine.skip_track("plan_1", stale["seek"]["track_token"])
        self.assertEqual(self.ma.calls, calls)

    async def test_scheduled_seek_updates_estimate_but_preserves_daily_budget(self):
        from listening.estimate import listening_estimate
        tracks = self.ma.playlists["library://playlist/1"]
        tracks[0]["duration"] = 1810
        await self.change_config(enabled=True, track_repeats=1, group_rounds=1)
        self.clock.now = self.clock.now.replace(hour=18, minute=0)
        await self.engine.tick()
        await self.listen(10)
        state = self.engine._state("plan_1")
        self.assertEqual(state["session"]["kind"], "scheduled")
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        for target, expected_days in [(10, 1), (50, 0), (3, 1)]:
            if target != 10:
                await self.engine.seek("plan_1", target, token)
                await self.engine.tick()
            result = listening_estimate(state["config"], state, tracks, self.clock.now)
            self.assertEqual((result["total"], result["done"], result["remaining"], result["days"]),
                             (1810, target, 1810 - target, expected_days))
            self.assertEqual(state["daily"]["played_seconds"], 10)
            self.assertEqual(state["session"]["remaining_seconds"], 1790)

    async def test_forward_and_backward_seek_bill_only_actual_listening(self):
        await self.change_config(manual_time_mode="shared")
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        before = self.engine.get_plan("plan_1")
        token = before["seek"]["track_token"]
        await self.engine.seek("plan_1", 500, token)
        self.assertEqual(self.ma.calls[-1], ("player_queues/seek", {"queue_id":"web-player", "position":500}))
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1790)
        await self.listen(5)
        await self.engine.seek("plan_1", 3, token)
        await self.engine.tick()
        await self.listen(2)
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["playback_state"], "Playing")
        self.assertEqual(after["daily"]["played_seconds"], 17)
        self.assertEqual(after["session"]["remaining_seconds"], 1783)
        await self.engine.command("plan_1", "pause")
        self.assertEqual(self.engine.listening_history()["days"][-1]["manual"], 17)
        self.assertEqual(after["progress"]["position"], 5)
        self.assertEqual(after["progress"]["repeat_index"], before["progress"]["repeat_index"])
        self.assertEqual(after["progress"]["round_index"], before["progress"]["round_index"])
        self.assertEqual(after["seek"]["track_token"], token)

    async def test_delayed_dlna_seek_confirms_already_advancing_audio_in_both_directions(self):
        await self.change_config(manual_time_mode="shared")
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        original_call = self.ma.call

        async def slow_call(command, args=None):
            result = await original_call(command, args)
            if command == "player_queues/seek":
                self.clock.advance(11)
                self.ma.current["elapsed_time"] = args["position"] + 9
            return result

        self.ma.call = slow_call
        for target in (500, 35):
            with self.subTest(target=target):
                played = self.engine.get_plan("plan_1")["daily"]["played_seconds"]
                await self.engine.seek("plan_1", target, token)
                self.ma.current["elapsed_time_last_updated"] = time.time()
                await self.engine.tick()
                confirmed = self.engine.get_plan("plan_1")
                self.assertTrue(confirmed["seek"]["available"])
                self.assertEqual(confirmed["daily"]["played_seconds"], played)
                self.ma.current.pop("elapsed_time_last_updated")
                await self.listen(12)
                after = self.engine.get_plan("plan_1")
                self.assertEqual(after["playback_state"], "Playing")
                self.assertAlmostEqual(after["progress"]["position"], target + 21, delta=0.1)
                self.assertAlmostEqual(after["daily"]["played_seconds"], played + 12, delta=0.1)

    async def test_stale_post_seek_samples_cannot_overwrite_target_or_bill_jump(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        with patch("listening.engine.time.time", return_value=1001):
            await self.engine.seek("plan_1", 500, token)
        self.ma.current.update(elapsed_time=10, elapsed_time_last_updated=1000)
        self.clock.advance(2)
        with patch("listening.engine.time.time", return_value=1003):
            await self.engine.tick()
        waiting = self.engine.get_plan("plan_1")
        self.assertEqual(waiting["progress"]["position"], 500)
        self.assertEqual(waiting["session"]["remaining_seconds"], 1790)
        self.assertFalse(waiting["seek"]["available"])
        self.ma.current.update(elapsed_time=500, elapsed_time_last_updated=1003)
        with patch("listening.engine.time.time", return_value=1003):
            await self.engine.tick()
        self.assertTrue(self.engine.get_plan("plan_1")["seek"]["available"])
        self.ma.current.pop("elapsed_time_last_updated")
        await self.listen(2)
        self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1788)

    async def test_seek_to_end_is_clamped_without_completing_occurrence(self):
        self.ma.playlists["library://playlist/1"] = copy.deepcopy(TRACKS)
        await self.engine.command("plan_1", "play")
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        after = await self.engine.seek("plan_1", 100000, token)
        self.assertEqual(after["progress"]["position"], 9)
        self.assertEqual(after["progress"]["repeat_index"], 0)
        self.ma.select(1, elapsed=0)
        await self.engine.tick()
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["playback_state"], "Paused")
        self.assertEqual(after["progress"]["repeat_index"], 0)
        self.assertFalse(after["progress"]["completed"])

    async def test_seek_token_rejects_old_session_reset_and_occurrence(self):
        await self.engine.command("plan_1", "play")
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        await self.engine.command("plan_1", "reset")
        await self.engine.command("plan_1", "play")
        count = len(self.ma.calls)
        with self.assertRaisesRegex(ValueError, "track changed"):
            await self.engine.seek("plan_1", 5, token)
        self.assertEqual(len(self.ma.calls), count)
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        self.ma.select(1, elapsed=0)
        with self.assertRaisesRegex(ValueError, "track changed"):
            await self.engine.seek("plan_1", 5, token)
        self.assertEqual(len(self.ma.calls), count)

    async def test_seek_rejects_foreign_unavailable_buffering_and_invalid_values(self):
        from listening.ma import MAError
        await self.engine.command("plan_1", "play")
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        before = copy.deepcopy(self.engine.get_plan("plan_1")["progress"])
        for value in (True, False, -1, 1.5, float("nan"), float("inf"), "5", None):
            with self.assertRaises(ValueError):
                await self.engine.seek("plan_1", value, token)
        for value in (None, "", 1, "a"*129):
            with self.assertRaises(ValueError):
                await self.engine.seek("plan_1", 5, value)
        count = len(self.ma.calls)
        self.ma.current["state"] = "buffering"
        with self.assertRaises(ValueError):
            await self.engine.seek("plan_1", 5, token)
        self.ma.current["state"] = "playing"
        original_item = copy.deepcopy(self.ma.current["current_item"])
        self.ma.current["current_item"] = {"queue_item_id":"foreign"}
        with self.assertRaises(ValueError):
            await self.engine.seek("plan_1", 5, token)
        self.ma.current["current_item"] = original_item
        self.ma.current["available"] = False
        with self.assertRaises(MAError):
            await self.engine.seek("plan_1", 5, token)
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"], before)

    async def test_paused_seek_does_not_interrupt_other_plan(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        await self.engine.command("plan_1", "pause")
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        config = self.engine.get_plan("plan_2")["config"]
        config["playlist_uri"] = "library://playlist/1"
        await self.engine.save_plan("plan_2", config=config)
        await self.engine.command("plan_2", "play")
        count = len(self.ma.calls)
        await self.engine.seek("plan_1", 125, token)
        self.assertEqual(len(self.ma.calls), count)
        self.assertEqual(self.engine.get_plan("plan_2")["playback_state"], "Playing")
        self.assertEqual(self.engine.get_plan("plan_1")["playback_state"], "Paused")

    async def test_seek_failure_does_not_invent_target_or_spend_budget(self):
        from listening.ma import MAError
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        before = self.engine.get_plan("plan_1")
        original = self.ma.call
        async def fail(command, args=None):
            if command == "player_queues/seek":
                self.ma.current["elapsed_time"] = 500  # Applied, response lost.
                raise MAError("Seek request failed")
            return await original(command, args)
        self.ma.call = fail
        with self.assertRaises(MAError):
            await self.engine.seek("plan_1", 500, before["seek"]["track_token"])
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["playback_state"], "Paused")
        self.assertEqual(after["progress"]["position"], 10)
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(self.ma.current["state"], "idle")

    async def test_track_transition_during_seek_is_rejected_before_cursor_commit(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        before = self.engine.get_plan("plan_1")
        original = self.ma.call
        async def race(command, args=None):
            result = await original(command, args)
            if command == "player_queues/seek":
                self.ma.select(1, elapsed=0)
            return result
        self.ma.call = race
        with self.assertRaisesRegex(ValueError, "track changed"):
            await self.engine.seek("plan_1", 500, before["seek"]["track_token"])
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["playback_state"], "Paused")
        self.assertEqual(after["progress"]["position"], 10)
        self.assertEqual(after["progress"]["repeat_index"], 0)
        self.assertEqual(after["session"]["remaining_seconds"], before["session"]["remaining_seconds"])
        self.assertEqual(self.ma.current["state"], "idle")

    async def test_foreign_queue_during_seek_is_not_paused_or_accepted(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        before = self.engine.get_plan("plan_1")
        original = self.ma.call
        async def race(command, args=None):
            result = await original(command, args)
            if command == "player_queues/seek":
                self.ma.current.update(current_item={"queue_item_id":"foreign"}, state="playing")
            return result
        self.ma.call = race
        count = len(self.ma.calls)
        with self.assertRaisesRegex(ValueError, "track changed"):
            await self.engine.seek("plan_1", 500, before["seek"]["track_token"])
        self.assertEqual([c for c,_ in self.ma.calls[count:]], ["player_queues/seek"])
        self.assertEqual(self.ma.current["state"], "playing")
        after = self.engine.get_plan("plan_1")
        self.assertEqual(after["playback_state"], "Paused")
        self.assertEqual(after["progress"]["position"], 10)
        self.assertEqual(after["progress"]["repeat_index"], 0)

    async def test_seek_is_unavailable_for_skipped_completed_ended_and_short_clips(self):
        await self.engine.command("plan_1", "play")
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        await self.engine.command("plan_1", "skip_today")
        self.assertFalse(self.engine.get_plan("plan_1")["seek"]["available"])
        with self.assertRaises(ValueError):
            await self.engine.seek("plan_1", 5, token)
        await self.engine.command("plan_1", "undo_skip")
        self.engine._state("plan_1")["session"].update(status="ended", remaining_seconds=0)
        self.assertFalse(self.engine.get_plan("plan_1")["seek"]["available"])
        await self.engine.command("plan_1", "play")
        self.engine._state("plan_1")["progress"]["completed"] = True
        self.assertFalse(self.engine.get_plan("plan_1")["seek"]["available"])
        self.engine._state("plan_1")["progress"]["completed"] = False
        self.engine._state("plan_1")["progress"]["snapshot"][0]["duration"] = 1.2
        self.assertFalse(self.engine.get_plan("plan_1")["seek"]["available"])

    async def test_midnight_rejects_seek_in_previous_day_session(self):
        await self.engine.command("plan_1", "play")
        await self.engine.command("plan_1", "pause")
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        self.clock.advance(24*3600)
        with self.assertRaises(ValueError):
            await self.engine.seek("plan_1", 50, token)
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["playback_state"], "Session ended")
        self.assertEqual(state["progress"]["position"], 0)

    async def test_unconfirmed_seek_timeout_preserves_bookmark_and_budget(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        await self.engine.seek("plan_1", 500, token)
        self.ma.current["elapsed_time"] = 10
        self.clock.advance(11)
        await self.engine.tick()
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["playback_state"], "Paused")
        self.assertEqual(state["progress"]["position"], 500)
        self.assertEqual(state["session"]["remaining_seconds"], 1790)
        self.assertIn("did not confirm", state["error"])
        self.assertEqual(self.ma.current["state"], "idle")

    async def test_restart_during_seek_confirmation_keeps_target_without_autoplay(self):
        await self.engine.command("plan_1", "play")
        await self.listen(10)
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        await self.engine.seek("plan_1", 500, token)
        self.ma.current["elapsed_time"] = 10
        self.clock.advance(5)
        reloaded = self.make_engine()
        count = len(self.ma.calls)
        await reloaded.tick()
        state = reloaded.get_plan("plan_1")
        self.assertEqual([c for c,_ in self.ma.calls[count:]], ["player_queues/pause"])
        self.assertEqual(state["playback_state"], "Paused")
        self.assertEqual(state["progress"]["position"], 500)
        self.assertEqual(state["session"]["remaining_seconds"], 1790)


class EOFResumeMA(FakeMA):
    """Reject the empty stream MA produces when a start lands at/after EOF."""

    async def call(self, command, args=None):
        if command == "player_queues/play_index":
            from listening.ma import MAError
            uri = self.items[args["index"]]["media_item"]["uri"]
            track = next(track for tracks in self.playlists.values() for track in tracks
                         if track["uri"] == uri)
            if args.get("seek_position", 0) >= track["duration"]:
                raise MAError("produced no audio data - start reached EOF")
        return await super().call(command, args)


class EOFResumeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from zoneinfo import ZoneInfo
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.temp.name)/"plans.sqlite")
        self.ma = EOFResumeMA()
        self.ma.playlists["library://playlist/1"] = [
            {"uri": f"library://track/{index}", "name": name, "duration": 10}
            for index, name in enumerate("ABC", 1)]
        self.clock = ListeningClock(ZoneInfo("Asia/Singapore"))
        self.engine = self.make_engine()
        config = self.engine.get_plan("plan_1")["config"]
        config.update(playlist_uri="library://playlist/1", track_repeats=2, group_rounds=2)
        await self.engine.save_plan("plan_1", config=config)

    def make_engine(self):
        return Engine(self.store, self.ma, "web-player", now=lambda: self.clock.now,
                      monotonic=lambda: self.clock.mono)

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    async def pause_at_c_eof(self, repeat_index=0, round_index=0):
        self.engine._state("plan_1")["progress"].update(
            track_index=2, repeat_index=repeat_index, round_index=round_index)
        await self.engine.command("plan_1", "play")
        self.clock.advance(10)
        self.ma.select(0, elapsed=10)
        await self.engine.command("plan_1", "pause")
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["progress"]["position"], 10)
        self.assertEqual(state["session"]["remaining_seconds"], 1790)
        return state

    def assert_start_position(self, position):
        starts = [args for command, args in self.ma.calls
                  if command == "player_queues/play_index"]
        self.assertEqual(starts[-1]["seek_position"], position)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], position)
        self.assertEqual(self.engine._active["last_position"], position)
        self.assertEqual(self.engine._active["account_position"], position)

    async def test_exact_eof_resume_replays_tail_before_advancing_repeat(self):
        before = await self.pause_at_c_eof()
        await self.engine.command("plan_1", "play")
        self.assert_start_position(9)
        resumed = self.engine.get_plan("plan_1")
        for key in ("track_index", "repeat_index", "round_index", "completed"):
            self.assertEqual(resumed["progress"][key], before["progress"][key])
        self.assertEqual(resumed["session"]["remaining_seconds"], 1790)
        self.clock.advance(1)
        self.ma.select(1, elapsed=0)
        await self.engine.tick()
        advanced = self.engine.get_plan("plan_1")
        self.assertEqual(advanced["progress"]["track_index"], 2)
        self.assertEqual(advanced["progress"]["repeat_index"], 1)
        self.assertEqual(advanced["progress"]["round_index"], 0)
        self.assertEqual(advanced["session"]["remaining_seconds"], 1789)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["progress"], advanced["progress"])

    async def test_final_occurrence_eof_resume_completes_final_round_once(self):
        await self.pause_at_c_eof(repeat_index=1, round_index=1)
        await self.engine.command("plan_1", "play")
        self.assert_start_position(9)
        self.assertFalse(self.engine.get_plan("plan_1")["progress"]["completed"])
        self.clock.advance(1)
        self.ma.select(0, elapsed=0, state="idle", ended=True)
        await self.engine.tick()
        completed = self.engine.get_plan("plan_1")
        self.assertTrue(completed["progress"]["completed"])
        self.assertEqual(completed["progress"]["round_index"], 2)
        calls = len(self.ma.calls)
        await self.engine.tick()
        await self.engine.command("plan_1", "play")
        self.assertEqual(len(self.ma.calls), calls)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"], completed["progress"])

    async def test_resume_cannot_count_an_immediate_empty_tail_as_completed(self):
        await self.pause_at_c_eof()
        await self.engine.command("plan_1", "play")
        self.ma.select(1, elapsed=0)
        await self.engine.tick()
        state = self.engine.get_plan("plan_1")
        self.assertEqual(state["playback_state"], "Paused")
        self.assertEqual(state["progress"]["track_index"], 2)
        self.assertEqual(state["progress"]["repeat_index"], 0)
        self.assertEqual(state["progress"]["round_index"], 0)
        self.assertFalse(state["progress"]["completed"])
        self.assertEqual(state["session"]["remaining_seconds"], 1790)

    async def test_paused_eof_bookmark_survives_restart_and_resumes_safely(self):
        before = await self.pause_at_c_eof(repeat_index=1)
        self.engine = self.make_engine()
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 10)
        await self.engine.command("plan_1", "play")
        self.assert_start_position(9)
        resumed = self.engine.get_plan("plan_1")
        self.assertEqual(resumed["session"]["id"], before["session"]["id"])
        self.assertEqual(resumed["session"]["remaining_seconds"], 1790)
        self.assertEqual(resumed["progress"]["repeat_index"], 1)

    async def test_stale_idle_tail_position_is_not_billed_again_at_confirmed_end(self):
        config = self.engine.get_plan("plan_1")["config"]
        config.update(manual_time_mode="shared", group_rounds=1)
        await self.engine.save_plan("plan_1", config=config)
        await self.pause_at_c_eof(repeat_index=1)
        await self.engine.command("plan_1", "play")
        self.assert_start_position(9)
        self.clock.advance(1)
        self.ma.select(0, elapsed=10)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["daily"]["played_seconds"], 11)
        # MA may replace its last extrapolated playing cursor with a slightly
        # older idle sample before it confirms that the stream ended.
        self.clock.advance(.3)
        self.ma.select(0, elapsed=9.7, state="idle")
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_1")["daily"]["played_seconds"], 11)
        self.clock.advance(5)
        self.ma.select(0, elapsed=0, state="idle", ended=True)
        await self.engine.tick()
        completed = self.engine.get_plan("plan_1")
        self.assertTrue(completed["progress"]["completed"])
        self.assertEqual(completed["progress"]["round_index"], 1)
        self.assertEqual(completed["daily"]["played_seconds"], 11)
        self.assertEqual(completed["daily"]["remaining_seconds"], 1789)

    async def check_terminal_playing_reset(self, repeat_index):
        config = self.engine.get_plan("plan_1")["config"]
        config.update(manual_time_mode="shared", group_rounds=1)
        await self.engine.save_plan("plan_1", config=config)
        await self.pause_at_c_eof(repeat_index=repeat_index)
        await self.engine.command("plan_1", "play")
        self.assert_start_position(9)
        self.clock.advance(1)
        if repeat_index == 0:
            # The next occurrence has the same URI but a different queue ID.
            # Its position must begin at zero instead of inheriting the tail.
            self.ma.select(1, elapsed=0)
            await self.engine.tick()
            self.assertEqual(self.engine.get_plan("plan_1")["progress"]["position"], 0)
            self.assertEqual(self.engine._active["account_position"], 0)
            self.clock.advance(10)
        last_index = 1-repeat_index
        self.ma.select(last_index, elapsed=10)
        await self.engine.tick()
        checkpoints = []
        # Real MA terminal telemetry reset elapsed time while still Playing,
        # then briefly advanced before publishing IDLE and confirmed ended.
        for delay, position in ((.2, .172), (.8, 1.008)):
            self.clock.advance(delay)
            self.ma.select(last_index, elapsed=position)
            await self.engine.tick()
            checkpoints.append(self.engine.get_plan("plan_1")["progress"]["position"])
        self.clock.advance(.2)
        self.ma.select(last_index, elapsed=0, state="idle")
        await self.engine.tick()
        self.clock.advance(5)
        self.ma.select(last_index, elapsed=0, state="idle", ended=True)
        await self.engine.tick()
        completed = self.engine.get_plan("plan_1")
        self.assertTrue(completed["progress"]["completed"])
        self.assertEqual(completed["progress"]["round_index"], 1)
        self.assertEqual(completed["daily"]["played_seconds"], 21-10*repeat_index)
        self.assertEqual(checkpoints, [10, 10])
        calls = len(self.ma.calls)
        await self.engine.tick()
        await self.engine.command("plan_1", "play")
        self.assertEqual(len(self.ma.calls), calls)
        self.assertEqual(self.engine.get_plan("plan_1")["progress"], completed["progress"])

    async def test_terminal_playing_reset_after_eof_resume_preserves_repeat_transition(self):
        await self.check_terminal_playing_reset(repeat_index=0)

    async def test_terminal_playing_reset_after_final_eof_resume_completes_once(self):
        await self.check_terminal_playing_reset(repeat_index=1)

    async def test_start_uses_safe_integer_cursor_and_matching_accounting_anchor(self):
        for duration, saved, expected in ((10, 6.5, 6), (10.9, 10.9, 9),
                                           (.4, .4, 0), (10, 100, 9)):
            with self.subTest(duration=duration, saved=saved):
                await self.engine.command("plan_1", "reset")
                self.ma.playlists["library://playlist/1"] = [
                    {"uri": "library://track/1", "name": "Clip", "duration": duration}]
                self.engine._state("plan_1")["progress"]["position"] = saved
                await self.engine.command("plan_1", "play")
                self.assert_start_position(expected)
                self.assertEqual(self.engine.get_plan("plan_1")["session"]["remaining_seconds"], 1800)

    async def test_restart_track_still_restarts_unless_explicit_bookmark_overrides_once(self):
        config = self.engine.get_plan("plan_1")["config"]
        config["resume"] = "restart_track"
        await self.engine.save_plan("plan_1", config=config)
        await self.pause_at_c_eof()
        await self.engine.command("plan_1", "play")
        self.assert_start_position(0)
        await self.engine.command("plan_1", "pause")
        token = self.engine.get_plan("plan_1")["seek"]["track_token"]
        await self.engine.seek("plan_1", 8, token)
        await self.engine.command("plan_1", "play")
        self.assert_start_position(8)
        await self.engine.command("plan_1", "pause")
        await self.engine.command("plan_1", "play")
        self.assert_start_position(0)


class ScheduleTests(unittest.TestCase):
    def test_next_run_respects_day_disabled_and_skip(self):
        from zoneinfo import ZoneInfo
        config = default_plan("plan_1")
        config["enabled"] = True
        now = datetime(2026, 11, 9, 17, 0, tzinfo=ZoneInfo("Asia/Singapore"))
        config["days"]["tue"]["enabled"] = False
        self.assertIn("2026-11-11T18:00", next_start(config, now, "2026-11-09"))

    def test_cannot_enable_without_playlist(self):
        config = default_plan("plan_1")
        config["enabled"] = True
        with self.assertRaises(ValueError):
            validate_config(config)

    def test_provider_uri_can_match_its_library_mapping(self):
        item = {"media_item": {"uri": "library://track/17", "provider_mappings": [
            {"provider_instance": "filesystem_local--abc", "provider_domain": "filesystem_local", "item_id": "lessons/A B.mp3"}]}}
        self.assertTrue(item_matches_uri(item,"filesystem_local--abc://track/lessons/A%20B.mp3"))
        self.assertFalse(item_matches_uri(item,"filesystem_local--abc://track/lessons/wrong.mp3"))


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_http_payload_raw_generator_and_safe_auth_errors(self):
        import aiohttp
        from aiohttp import web
        from aiohttp.test_utils import TestServer
        from listening.ma import MAError, MusicAssistant

        received = []

        async def handle(request):
            data = await request.json()
            received.append((data,request.headers.get("Authorization")))
            if data["command"] == "forbidden":
                return web.json_response({"error":"secret should not be exposed"},status=403)
            if data["command"] == "music/playlists/playlist_tracks":
                return web.json_response(TRACKS)
            return web.json_response([{"uri":"library://playlist/1","name":"Example","item_id":"1","provider":"library"}])

        app = web.Application()
        app.router.add_post("/api",handle)
        server = TestServer(app)
        await server.start_server()
        try:
            async with aiohttp.ClientSession() as session:
                ma = MusicAssistant(str(server.make_url("/")),"fixture-token",session)
                self.assertEqual((await ma.catalog())[0]["uri"],"library://playlist/1")
                self.assertEqual(await ma.playlist_tracks("library://playlist/1"),TRACKS)
                self.assertEqual(received[-1][0]["args"]["provider_instance_id_or_domain"],"library")
                self.assertEqual(received[-1][1],"Bearer fixture-token")
                await ma.seek("web-player", 135)
                self.assertEqual(received[-1][0]["command"], "player_queues/seek")
                self.assertEqual(received[-1][0]["args"], {"queue_id":"web-player", "position":135})
                count = len(received)
                for value in (True, -1, 1.5, "135"):
                    with self.assertRaises(ValueError):
                        await ma.seek("web-player", value)
                self.assertEqual(len(received), count)
                with self.assertRaises(MAError) as caught:
                    await ma.call("forbidden")
                self.assertNotIn("fixture-token",str(caught.exception))
                self.assertNotIn("secret",str(caught.exception))
        finally:
            await server.close()
