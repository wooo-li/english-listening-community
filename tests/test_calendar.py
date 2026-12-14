"""Daily starts use one real local-clock occurrence, without real playback."""

from datetime import datetime
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

from listening.engine import Engine, calendar_start, default_plan, next_start
from listening.store import Store


def scheduled_config(start):
    config = default_plan("plan_1")
    config.update(enabled=True, playlist_uri="library://playlist/fixture")
    for day in config["days"].values():
        day.update(enabled=True, start=start, minutes=30)
    return config


class CalendarPreviewTests(unittest.TestCase):
    def test_naive_clock_is_rejected_instead_of_using_the_host_timezone(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            calendar_start(datetime(2026, 3, 8, 1, 0), "02:30")

    def test_utc_start_is_stable_and_passed_start_moves_to_next_day(self):
        zone = ZoneInfo("UTC")
        config = scheduled_config("18:00")
        self.assertEqual(next_start(config, datetime(2026, 3, 8, 17, 0, tzinfo=zone)), "2026-03-08T18:00:00+00:00")
        self.assertEqual(next_start(config, datetime(2026, 3, 8, 18, 1, tzinfo=zone)), "2026-03-09T18:00:00+00:00")

    def test_spring_forward_nonexistent_start_skips_to_next_valid_day(self):
        zone = ZoneInfo("America/New_York")
        config = scheduled_config("02:30")
        self.assertEqual(next_start(config, datetime(2026, 3, 8, 1, 0, tzinfo=zone)), "2026-03-09T02:30:00-04:00")

    def test_fall_back_uses_only_first_occurrence_in_next_start(self):
        zone = ZoneInfo("America/New_York")
        config = scheduled_config("01:30")
        self.assertEqual(next_start(config, datetime(2026, 11, 1, 0, 45, tzinfo=zone)), "2026-11-01T01:30:00-04:00")
        self.assertEqual(next_start(config, datetime(2026, 11, 1, 1, 0, tzinfo=zone, fold=1)), "2026-11-02T01:30:00-05:00")


class CalendarSchedulingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="listening-calendar-test-")
        self.store = Store(Path(self.temp.name)/"calendar.sqlite3")

    async def asyncTearDown(self):
        self.store.close()
        self.temp.cleanup()

    async def engine_at(self, zone, now, start, minutes=30):
        self.clock = now
        ma = SimpleNamespace(playlist_tracks=AsyncMock(return_value=[
            {"uri": "library://track/fixture", "name": "Fixture", "duration": 60}]))
        engine = Engine(self.store, ma, "fixture-player", zone, now=lambda: self.clock,
                        monotonic=lambda: 100.0)
        config = scheduled_config(start)
        for day in config["days"].values():
            day["minutes"] = minutes
        await engine.save_plan("plan_1", config=config)
        engine._start = AsyncMock()
        return engine

    async def test_spring_forward_missing_start_does_not_fire_in_catchup_window(self):
        zone = ZoneInfo("America/New_York")
        engine = await self.engine_at("America/New_York", datetime(2026, 3, 8, 3, 5, tzinfo=zone), "02:30", 120)
        await engine._schedule()
        engine._start.assert_not_awaited()

    async def test_fall_back_same_local_start_only_runs_once(self):
        zone = ZoneInfo("America/New_York")
        engine = await self.engine_at("America/New_York", datetime(2026, 11, 1, 1, 35, tzinfo=zone, fold=0), "01:30", 120)
        await engine._schedule()
        engine._start.assert_awaited_once()
        self.clock = datetime(2026, 11, 1, 1, 35, tzinfo=zone, fold=1)
        await engine._schedule()
        engine._start.assert_awaited_once()

    async def test_pause_window_records_first_fall_occurrence_even_during_second_hour(self):
        zone = ZoneInfo("America/New_York")
        engine = await self.engine_at("America/New_York", datetime(2026, 11, 1, 1, 35, tzinfo=zone, fold=1), "01:30", 120)
        state = engine._state("plan_1")
        state["daily"]["scheduled_pending"] = True
        engine._consume_current_window(state)
        self.assertEqual(state["last_schedule"], "2026-11-01T01:30:00-04:00")
        self.assertFalse(state["daily"]["scheduled_pending"])

    async def test_fall_first_start_catchup_window_uses_real_elapsed_minutes(self):
        zone = ZoneInfo("America/New_York")
        engine = await self.engine_at("America/New_York", datetime(2026, 11, 1, 1, 35, tzinfo=zone, fold=1), "01:30", 30)
        await engine._schedule()
        engine._start.assert_not_awaited()

    async def test_exact_end_excludes_new_starts_but_keeps_deferred_sessions(self):
        at_end = datetime(2026, 12, 14, 18, 30, tzinfo=ZoneInfo("Asia/Singapore"))
        engine = await self.engine_at("Asia/Singapore", at_end, "18:00")
        state = engine._state("plan_1")
        await engine._schedule()
        engine._start.assert_not_awaited()
        state["last_schedule"] = "2026-12-14T18:00:00+08:00"
        state["daily"].update(scheduled_pending=True, pending_start=state["last_schedule"])
        await engine._schedule()
        engine._start.assert_awaited_once()
        self.assertFalse(state["daily"]["scheduled_pending"])

    async def test_pause_after_window_clears_pending_without_consuming_tomorrow(self):
        late = datetime(2026, 12, 14, 19, 0, tzinfo=ZoneInfo("Asia/Singapore"))
        engine = await self.engine_at("Asia/Singapore", late, "18:00")
        state = engine._state("plan_1")
        state["daily"]["scheduled_pending"] = True
        engine._consume_current_window(state)
        self.assertEqual(state["last_schedule"], "2026-12-14T18:00:00+08:00")
        self.assertFalse(state["daily"]["scheduled_pending"])
        self.assertEqual(engine.get_plan("plan_1")["next_run"], "2026-12-15T18:00:00+08:00")

    async def test_midnight_does_not_reopen_yesterdays_late_window(self):
        midnight = datetime(2026, 12, 15, 0, 0, tzinfo=ZoneInfo("Asia/Singapore"))
        engine = await self.engine_at("Asia/Singapore", midnight, "23:50")
        await engine._schedule()
        engine._start.assert_not_awaited()
        self.assertEqual(engine.get_plan("plan_1")["next_run"], "2026-12-15T23:50:00+08:00")
