"""Inject SQLite failures and verify visible checkpoints using a second connection."""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from zoneinfo import ZoneInfo

from listening.engine import Engine
from listening.store import Store
from test_engine import FakeMA, ListeningClock


class PlaybackTransactionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "listening.sqlite3"
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.reader = Store(self.path)
        self.addCleanup(self.reader.close)
        self.clock = ListeningClock(ZoneInfo("UTC"))
        self.ma = FakeMA()
        self.ma.playlists["library://playlist/1"][0]["duration"] = 3600
        self.engine = self.reopen()
        self.plan = "plan_3"
        config = self.engine.get_plan(self.plan)["config"]
        config.update(playlist_uri="library://playlist/1", enabled=True)
        await self.engine.save_plan(self.plan, config=config)

    def reopen(self):
        return Engine(self.store, self.ma, "speaker", now=lambda: self.clock.now,
                      monotonic=lambda: self.clock.mono)

    def snapshot(self):
        return (self.reader.get("plan:" + self.plan), self.reader.items("engine:"),
                self.reader.listening_totals("2026-11-09", "2026-11-09"))

    def reject(self, operation, condition):
        with self.store.write_transaction() as db:
            db.execute(f"""CREATE TEMP TRIGGER fail_checkpoint BEFORE {operation} ON state
                           WHEN {condition} BEGIN SELECT RAISE(ABORT, 'power loss'); END""")

    async def start_and_listen(self):
        await self.engine.command(self.plan, "play")
        self.clock.advance(15)
        self.ma.select(0, elapsed=15)
        await self.engine.tick()

    async def test_failed_ownership_write_never_commits_playing_or_starts_audio(self):
        before = self.snapshot()
        self.reject("INSERT", "NEW.key='engine:active'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "power loss"):
            await self.engine.command(self.plan, "play")
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(any(cmd == "player_queues/play_index" for cmd, _ in self.ma.calls))

    async def test_failed_periodic_snapshot_rolls_back_cursor_and_history(self):
        await self.start_and_listen()
        before = self.snapshot()
        self.reject("UPDATE", "NEW.key='engine:active'")
        self.clock.advance(10)
        self.ma.select(0, elapsed=25)
        with self.assertLogs("listening.events", level="INFO") as captured:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "power loss"):
                await self.engine.tick()
            self.assertEqual(self.snapshot(), before)
            with self.store.write_transaction() as db:
                db.execute("DROP TRIGGER fail_checkpoint")
            restarted = self.reopen()
            await restarted.tick()
        events = {r.event_name: r.event_fields for r in captured.records}
        failure = events["checkpoint_failed"]
        self.assertEqual((failure["stage"], failure["outcome"]), ("queue", "rolled_back"))
        self.assertEqual(failure["sqlite_error"], "SQLITE_CONSTRAINT_TRIGGER")
        self.assertEqual(failure["attempted_position_seconds"], 25)
        self.assertEqual(events["checkpoint_writes_blocked"]["plan_id"], self.plan)
        self.assertEqual(events["recovery_pending"]["position_seconds"], 15)
        self.assertEqual(events["recovery_completed"]["session_id"], failure["session_id"])
        self.assertNotIn("power loss", str(failure))

    async def test_failed_pause_keeps_recovery_identity_and_last_durable_position(self):
        await self.start_and_listen()
        before = self.snapshot()
        self.reject("UPDATE", "NEW.key='plan:plan_3'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "power loss"):
            await self.engine.command(self.plan, "pause")
        self.assertEqual(self.snapshot(), before)
        with self.store.write_transaction() as db:
            db.execute("DROP TRIGGER fail_checkpoint")
        with self.assertRaisesRegex(RuntimeError, "Reload required"):
            await self.engine.tick()
        await self.engine.close()
        self.assertEqual(self.snapshot(), before)
        restarted = self.reopen()
        await restarted.tick()
        self.assertEqual(restarted.get_plan(self.plan)["playback_state"], "Paused")
        self.assertEqual(restarted.get_plan(self.plan)["progress"]["position"], 15)
        self.assertIsNone(self.reader.get("engine:active"))

    async def test_failed_hold_cannot_commit_a_partial_pause(self):
        await self.start_and_listen()
        before = self.snapshot()
        self.reject("INSERT", "NEW.key='engine:automatic_hold'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "power loss"):
            await self.engine.command(self.plan, "pause")
        self.assertEqual(self.snapshot(), before)

    async def test_pending_offline_recovery_survives_unrelated_plan_save(self):
        await self.start_and_listen()
        before = self.reader.get("engine:active")
        self.ma.current["available"] = False
        restarted = self.reopen()
        await restarted.tick()
        await restarted.update_draft("plan_2", "name", "Independent plan")
        self.assertEqual(self.reader.get("engine:active")["identifiers"], before["identifiers"])
        self.assertEqual(self.reader.get("engine:active")["session_id"], before["session_id"])

    async def test_failed_end_does_not_erase_ownership_or_announce_success(self):
        await self.start_and_listen()
        before = self.snapshot()
        self.reject("DELETE", "OLD.key='engine:active'")
        self.clock.advance(1785)
        self.ma.select(0, elapsed=1800)
        with self.assertLogs("listening.events", level="INFO") as captured:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "power loss"):
                await self.engine.tick()
            self.assertEqual(self.snapshot(), before)
        events = {r.event_name: r.event_fields for r in captured.records}
        self.assertEqual(events["checkpoint_failed"]["attempted_position_seconds"], 1800)
        self.assertNotIn("session_ended", events)
        self.assertEqual([cue for _, _, cue in self.ma.announcements], ["start"])

    async def test_skip_today_commits_one_complete_checkpoint(self):
        await self.start_and_listen()
        commits = []
        self.store._connection.set_trace_callback(lambda sql: commits.append(sql) if sql == "COMMIT" else None)
        await self.engine.command(self.plan, "skip_today")
        plan, recovery, history = self.snapshot()
        self.assertEqual(len(commits), 1)
        self.assertEqual(plan["skipped_date"], self.clock.now.date().isoformat())
        self.assertEqual(plan["session"]["status"], "paused")
        self.assertNotIn("engine:active", recovery)
        self.assertEqual(recovery["engine:automatic_hold"], self.clock.now.isoformat())
        self.assertEqual(history, {"2026-11-09": (0, 15)})
