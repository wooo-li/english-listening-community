"""Black-box playback contracts recorded against v3.0.9, with no real clock or speaker."""
from pathlib import Path
import tempfile
import unittest
from zoneinfo import ZoneInfo

from listening.engine import Engine
from listening.store import Store
from test_engine import FakeMA, ListeningClock


class ListeningBaseline(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "listening.sqlite3"
        self.clock = ListeningClock(ZoneInfo("Asia/Singapore"))
        self.ma = FakeMA()
        self.ma.playlists["library://playlist/1"] = [
            {"uri": "library://track/3", "name": "Story", "duration": 3600}]
        self.plan = "plan_3"
        self.open_engine()
        config = self.current()["config"]
        config.update(playlist_uri="library://playlist/1", enabled=True,
                      page_language="zh", announcements=True)
        await self.engine.save_plan(self.plan, config=config)

    def open_engine(self):
        self.store = Store(self.path)
        self.addCleanup(self.store.close)
        self.engine = Engine(self.store, self.ma, "speaker", timezone="Asia/Singapore",
                             now=lambda: self.clock.now, monotonic=lambda: self.clock.mono,
                             plan_management=True)

    def current(self):
        return self.engine.get_plan(self.plan)

    async def listen(self, seconds):
        self.clock.advance(seconds)
        self.ma.current["elapsed_time"] += seconds
        await self.engine.tick()

    def assert_time(self, position, remaining, scheduled, manual):
        plan = self.current()
        self.assertEqual(plan["progress"]["position"], position)
        self.assertEqual(plan["session"]["remaining_seconds"], remaining)
        self.assertEqual(self.engine.listening_history()["days"][-1],
                         {"date": "2026-11-09", "scheduled": scheduled, "manual": manual})

    async def test_scheduled_pause_restart_resume_and_finish(self):
        self.clock.advance(599)
        await self.engine.tick()
        self.assertFalse(self.ma.calls)
        self.clock.advance(1)
        await self.engine.tick()
        await self.listen(600)
        await self.engine.command(self.plan, "pause")
        self.assert_time(600, 1200, 600, 0)
        await self.engine.close()
        self.store.close()
        self.clock.advance(120)
        self.open_engine()
        await self.engine.tick()
        self.assertEqual(self.current()["playback_state"], "Paused")
        self.assert_time(600, 1200, 600, 0)
        await self.engine.command(self.plan, "play")
        self.assertEqual(self.ma.current["elapsed_time"], 600)
        await self.listen(1200)
        await self.listen(30)
        self.assertEqual(self.current()["playback_state"], "Session ended")
        self.assert_time(1800, 0, 1800, 0)
        self.assertEqual(self.ma.current["state"], "idle")
        self.assertEqual(self.ma.announcements, [("speaker", "zh", "start"), ("speaker", "zh", "end")])

    async def test_disabled_schedule_does_not_consume_manual_or_daily_time(self):
        await self.engine.set_schedule(self.plan, False, self.current()["revision"])
        await self.engine.command(self.plan, "play")
        await self.listen(30)
        await self.engine.command(self.plan, "pause")
        self.clock.advance(600)
        await self.engine.tick()
        self.assertEqual(self.current()["playback_state"], "Paused")
        await self.engine.command(self.plan, "play")
        await self.listen(10)
        self.assert_time(40, 1760, 0, 40)
        self.assertFalse(self.current()["config"]["enabled"])
        self.assertEqual(self.current()["daily"]["played_seconds"], 0)
        self.assertEqual(self.ma.announcements, [("speaker", "zh", "start")])

    async def test_abrupt_restart_does_not_charge_downtime_or_replay(self):
        await self.engine.command(self.plan, "play")
        await self.listen(25)
        self.store.close()  # No engine.close(), as on an interrupted service.
        self.clock.advance(90)
        self.open_engine()
        await self.engine.tick()
        await self.engine.tick()
        self.assert_time(25, 1775, 0, 25)
        self.assertEqual(self.current()["playback_state"], "Paused")
        self.assertEqual(self.ma.current["state"], "idle")
        self.assertEqual(sum(cmd == "player_queues/play_index" for cmd, _ in self.ma.calls), 1)
