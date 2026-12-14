"""Session budgets and measured listening time with explicit clocks."""
from copy import deepcopy
from datetime import UTC, datetime, timedelta
import unittest

from listening import sessions
from listening.plans import default_plan


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 14, 23, 59, 57, tzinfo=UTC)
        self.config = default_plan("plan_3", "room")
        self.daily = sessions.daily_budget(None, self.config, self.now)
        self.active = dict(index=0, last_position=0, account_observed=10, account_wall=self.now.isoformat())

    def test_separate_manual_listening_does_not_spend_daily_target(self):
        session, budget = sessions.allocate(self.daily, self.config, self.now, "1", scheduled=False)
        self.assertIsNone(budget)
        remaining, daily, _ = sessions.account(session, self.daily, self.active, 0, 9,
                                                now=self.now, monotonic=12, rendered=None)
        self.assertEqual(remaining, 1798)
        self.assertEqual(daily, {"listening_seconds": {"manual": 2, "scheduled": 0}})

    def test_shared_and_scheduled_use_frozen_remaining_target(self):
        self.daily.update(initialized=True, target_seconds=60, played_seconds=50)
        for scheduled in (True, False):
            config = dict(self.config, manual_time_mode="separate" if scheduled else "shared")
            session, budget = sessions.allocate(self.daily, config, self.now, "1", scheduled=scheduled)
            self.assertEqual(session["allocated_seconds"], 10)
            remaining, changes, _ = sessions.account(session, budget, self.active, 0, 40,
                                                     now=self.now, monotonic=50, rendered=None)
            self.assertEqual((remaining, changes["played_seconds"]), (0, 60))
            self.assertEqual(changes["listening_seconds"][session["kind"]], 10)
            self.assertEqual(self.daily["played_seconds"], 50)

    def test_lagging_report_and_render_limit(self):
        session, budget = sessions.allocate(self.daily, self.config, self.now, "1", scheduled=True)
        active = dict(self.active, account_position=4, managed_charged=4)
        remaining, _, anchors = sessions.account(session, budget, active, 0, 3,
                                                 now=self.now, monotonic=12, rendered=5)
        self.assertEqual(anchors["account_position"], 4)
        self.assertEqual(anchors["account_credit"], 2)
        self.assertEqual(remaining, 1800)
        remaining, _, anchors = sessions.account(session, budget, {**active, **anchors}, 0, 7,
                                                 now=self.now, monotonic=13, rendered=5)
        self.assertEqual(remaining, 1799)
        self.assertEqual(anchors["managed_charged"], 5)

    def test_midnight_caps_credit_and_ends_paused_session(self):
        session, budget = sessions.allocate(self.daily, self.config, self.now, "1", scheduled=True)
        tomorrow = self.now + timedelta(seconds=8)
        remaining, _, _ = sessions.account(session, budget, self.active, 0, 8,
                                           now=tomorrow, monotonic=18, rendered=None)
        self.assertEqual(remaining, 1797)
        session.update(remaining_seconds=remaining)
        session.update(sessions.stopped(session, finish=False))
        self.assertTrue(sessions.resumable(session, self.now))
        self.assertFalse(sessions.resumable(session, tomorrow))
        state = dict(session=session, config=self.config, daily=budget, progress={"position": 3})
        original = deepcopy(state)
        changes = sessions.day_changes(state, tomorrow)
        self.assertEqual(state, original)
        self.assertEqual(changes["progress"], {"position": 3, "session_remaining": 0})
        self.assertEqual(changes["session"]["status"], "ended")
        self.assertFalse(changes["daily"]["initialized"])
        self.assertEqual(sessions.day_changes(dict(state, archived=True), tomorrow), {})
