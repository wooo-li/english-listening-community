import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from listening.engine import default_plan, new_progress
from listening.estimate import listening_estimate


class EstimateTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 11, 23, 12, tzinfo=ZoneInfo("Asia/Singapore"))
        self.config = default_plan("plan_1")
        self.config.update(enabled=True, track_repeats=2, group_rounds=2)
        self.config["days"] = {day: {"enabled": day in ("mon", "sat"), "minutes": 10, "start": "18:15"}
                               for day in self.config["days"]}
        self.tracks = [{"duration": 100}, {"duration": 200}, {"duration": 300}]
        self.state = {"progress": new_progress(), "config": self.config}

    def estimate(self, **args):
        return listening_estimate(self.config, self.state, self.tracks, self.now, **args)

    def test_variable_tracks_repeats_rounds_and_weekend(self):
        self.state["progress"].update(round_index=1, track_index=1, repeat_index=1, position=30)
        self.assertEqual(self.estimate(), {"done": 1630, "remaining": 770, "total": 2400,
                                          "days": 5, "date": "2026-11-28"})
        self.assertEqual(self.estimate(reset=True)["done"], 0)

    def test_current_round_uses_snapshot(self):
        self.state["progress"].update(snapshot=[{"duration": 50}], position=5)
        result = self.estimate()
        self.assertEqual((result["done"], result["total"]), (5,1300))

    def test_disabled_empty_unknown_complete(self):
        self.config["enabled"] = False
        self.assertEqual(self.estimate()["reason"], "disabled")
        self.state["progress"]["completed"] = True
        self.assertEqual(self.estimate()["remaining"], 0)
        self.tracks[0]["duration"] = 0
        self.assertEqual(self.estimate()["reason"], "unknown_duration")
        self.tracks.clear()
        self.assertEqual(self.estimate()["reason"], "empty")

    def test_calendar_today_partial_and_skipped(self):
        self.config.update(track_repeats=1, group_rounds=1)
        self.assertEqual(self.estimate()["days"], 0)
        self.state["daily"] = {"date":"2026-11-23", "initialized":True, "target_seconds":600, "played_seconds":300}
        self.assertEqual(self.estimate()["days"], 5)
        self.now = self.now.replace(hour=22)
        self.assertEqual(self.estimate()["days"], 5)
        self.state["session"] = {"date":"2026-11-23","kind":"scheduled","status":"playing","remaining_seconds":600}
        self.assertEqual(self.estimate()["days"], 0)
        self.state["skipped_date"] = "2026-11-23"
        self.assertEqual(self.estimate()["days"], 5)

    def test_none_enabled_and_dst_gap(self):
        for day in self.config["days"].values():
            day["enabled"] = False
        self.assertEqual(self.estimate()["reason"], "no_days")
        self.now = datetime(2026,3,7,10,tzinfo=ZoneInfo("America/New_York"))
        self.config["days"]["sun"] = {"enabled":True, "start":"02:30","minutes":120}
        self.assertEqual(self.estimate()["date"], "2026-03-15")
