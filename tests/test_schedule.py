"""Calendar contracts that run with the Python standard library alone."""
from copy import deepcopy
from datetime import datetime, timedelta
import unittest
from zoneinfo import ZoneInfo

from listening.schedule import DAYS, calendar_start, consumable_start, due_start, next_start


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.start = datetime(2026, 12, 14, 18, tzinfo=ZoneInfo("Asia/Singapore"))
        self.rule = {"enabled": True, "start": "18:00", "minutes": 30}
        self.config = {"enabled": True, "days": {
            day: dict(self.rule, enabled=day == "mon") for day in DAYS}}

    def test_next_start_is_strictly_future_and_searches_a_full_week(self):
        before = self.start - timedelta(seconds=1)
        next_monday = "2026-12-21T18:00:00+08:00"
        self.assertEqual(next_start(self.config, before), self.start.isoformat())
        self.assertEqual(next_start(self.config, before, "2026-12-14"), next_monday)
        self.assertEqual(next_start(self.config, self.start), next_monday)
        self.config["enabled"] = False
        self.assertIsNone(next_start(self.config, before))
        self.config["enabled"] = True
        self.config["days"]["mon"]["enabled"] = False
        self.assertIsNone(next_start(self.config, before))

    def test_candidate_window_includes_start_and_excludes_end(self):
        original = deepcopy(self.rule)
        for seconds, expected in [(-1, None), (0, self.start), (1799, self.start), (1800, None)]:
            with self.subTest(seconds=seconds):
                self.assertEqual(due_start(self.start + timedelta(seconds=seconds), self.rule,
                                           last_schedule=None, pending=False), expected)
        self.assertEqual(self.rule, original)

    def test_duplicate_is_suppressed_but_pending_session_can_wait(self):
        key = self.start.isoformat()
        self.assertIsNone(due_start(self.start, self.rule, last_schedule=key, pending=False))
        later = self.start + timedelta(hours=1)
        self.assertEqual(due_start(later, self.rule, last_schedule=key, pending=True), self.start)
        self.assertEqual(consumable_start(later, self.rule), self.start)
        self.assertIsNone(consumable_start(self.start - timedelta(seconds=1), self.rule))

    def test_disabled_weekday_is_visible_for_diagnostics_but_not_consumed(self):
        rule = dict(self.rule, enabled=False)
        self.assertEqual(due_start(self.start, rule, last_schedule=None, pending=False), self.start)
        self.assertIsNone(consumable_start(self.start, rule))

    def test_missing_spring_start_cannot_be_replayed(self):
        now = datetime(2026, 3, 8, 3, 5, tzinfo=ZoneInfo("America/New_York"))
        rule = dict(self.rule, start="02:30")
        self.assertIsNone(calendar_start(now, rule["start"]))
        self.assertIsNone(due_start(now, rule, last_schedule=None, pending=True))
        self.assertIsNone(consumable_start(now, rule))

    def test_half_hour_clock_reversal_uses_elapsed_time(self):
        zone = ZoneInfo("Australia/Lord_Howe")
        now = datetime(2026, 4, 5, 1, 45, tzinfo=zone, fold=1)
        rule = dict(self.rule, start="01:45")
        self.assertEqual(calendar_start(now, rule["start"]).isoformat(), "2026-04-05T01:45:00+11:00")
        self.assertIsNone(due_start(now, rule, last_schedule=None, pending=False))
        self.assertEqual(consumable_start(now, rule).isoformat(), "2026-04-05T01:45:00+11:00")
