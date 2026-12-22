"""Interrupted and repeated startup with legacy household state."""
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from listening.engine import Engine
from listening.store import Store
from test_engine import FakeMA


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = Store(root / "state.sqlite3")
        self.addCleanup(self.store.close)
        self.now = datetime(2026, 1, 5, 10, tzinfo=timezone.utc)
        self.ma = FakeMA()
        self.start()
        first = self.store.get("plan:plan_1")
        first.pop("fallback_cover")
        first["progress"].pop("cursor_id")
        first["progress"].update(session_date="2026-01-05", session_remaining=43)
        first["config"].pop("player_id")
        first["daily"]["listening_seconds"] = {"manual": 17, "scheduled": 2}
        self.store.set("plan:plan_1", first)
        second = self.store.get("plan:plan_2")
        second["progress"]["completed"] = True
        self.store.set("plan:plan_2", second)

    def start(self):
        return Engine(self.store, self.ma, "room", now=lambda: self.now, plan_management=True)

    def test_interruption_after_first_checkpoint_then_two_reloads(self):
        save = self.store.save_plan

        def fail_second(state, **kwargs):
            if state["id"] == "plan_2":
                raise OSError("simulated write failure")
            save(state, **kwargs)

        with patch.object(self.store, "save_plan", fail_second), self.assertRaises(OSError):
            self.start()
        partial = self.store.get("plan:plan_1")
        self.start()
        snapshot = self.store.items()
        self.start()
        self.assertEqual(snapshot, self.store.items())
        state = snapshot["plan:plan_1"]
        self.assertEqual(state["progress"]["cursor_id"], partial["progress"]["cursor_id"])
        self.assertEqual(state["fallback_cover"], partial["fallback_cover"])
        self.assertEqual(state["session"]["remaining_seconds"], 43)
        self.assertEqual(state["session"]["config"]["player_id"], "room")
        self.assertEqual(snapshot["plan:plan_2"]["archived"]["reason"], "completed")
        self.assertEqual(snapshot["engine:automatic_hold"], self.now.isoformat())
        self.assertEqual(self.store.listening_totals("2026-01-05", "2026-01-05")["2026-01-05"], (2, 17))
        self.assertFalse(self.ma.calls)

    def test_interrupted_queue_uses_only_owner_snapshot(self):
        config = self.store.get("plan:plan_3")["config"]
        config["player_id"] = "other"
        self.store.set("engine:active", {"plan_id": "plan_3", "config": config, "identifiers": []})
        first = self.start()
        second = self.start()
        self.assertEqual(first._pending_recovery, second._pending_recovery)
        self.assertEqual(second._pending_recovery["player_id"], "other")
        self.assertEqual(second._plans["plan_1"]["session"]["config"]["player_id"], "room")
        self.assertFalse(self.ma.calls)
