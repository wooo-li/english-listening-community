"""Phase 3 concurrency contracts using simulated outputs and explicit interleavings."""
import asyncio
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from listening.engine import Engine
from listening.library import Library, LibraryProblem
from listening.plans import default_plan
from listening.store import Store
from test_engine import FakeMA, ListeningClock
from test_library import FakeMA as Catalog
from tools import pre_upgrade


class LibraryContention(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.store = Store(root / "listening.sqlite3")
        self.addCleanup(self.store.close)
        self.clock = ListeningClock(ZoneInfo("UTC"))
        self.audio = FakeMA()
        self.audio.playlists["library://playlist/1"][0]["duration"] = 3600
        self.engine = Engine(self.store, self.audio, "room", now=lambda: self.clock.now,
                             monotonic=lambda: self.clock.mono)
        self.catalog = Catalog()
        self.catalog.playlist("Playing")
        self.other = self.catalog.playlist("Unrelated")
        self.library = Library(self.catalog, None, self.engine, self.store, self.catalog.catalog)
        self.config = dict(default_plan("plan_3", "room"), playlist_uri="library://playlist/1",
                           announcements=False)
        self.config["days"]["mon"]["minutes"] = 1

    async def stall_delete(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.catalog.call

        async def stall(command, args):
            if command == "music/playlists/get":
                entered.set()
                await release.wait()
                raise TimeoutError("simulated catalog timeout")
            return await original(command, args)

        self.catalog.call = stall
        deletion = asyncio.create_task(self.library.delete({"uri": self.other["uri"]}))
        await asyncio.wait_for(entered.wait(), 2)
        return deletion, release

    async def test_pause_during_unrelated_delete(self):
        await self.engine.save_plan("plan_3", config=self.config)
        await self.engine.command("plan_3", "play")
        deletion, release = await self.stall_delete()
        pause = asyncio.create_task(self.engine.command("plan_3", "pause"))
        try:
            await asyncio.sleep(0)
            # Phase 3.4 will require completion before the catalog responds.
            self.assertFalse(pause.done())
        finally:
            release.set()
            with self.assertRaises(TimeoutError):
                await deletion
        await pause
        self.assertEqual(self.engine.get_plan("plan_3")["playback_state"], "Paused")

    async def test_schedule_during_unrelated_delete(self):
        await self.engine.save_plan("plan_3", config=dict(self.config, enabled=True))
        self.clock.advance(600)
        deletion, release = await self.stall_delete()
        tick = asyncio.create_task(self.engine.tick())
        try:
            await asyncio.sleep(0)
            self.assertFalse(tick.done())
            self.clock.advance(30)
        finally:
            release.set()
            with self.assertRaises(TimeoutError):
                await deletion
        await tick
        self.assertEqual(self.engine.get_plan("plan_3")["playback_state"], "Playing")
        self.assertEqual(self.clock.now.second, 30)

    async def test_unsaved_provider_alias_protects_playlist(self):
        await self.engine.update_draft("plan_3", "playlist_uri", "builtin://playlist/2")
        detail = await self.library.detail(self.other["uri"])
        with self.assertRaises(LibraryProblem) as error:
            await self.library.delete(detail)
        self.assertEqual(error.exception.code, "in_use")
        self.assertIn("2", self.catalog.items)


class UpgradeWindow(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "config.json"
        self.path.write_text(json.dumps({"data_dir": str(root), "timezone": "UTC"}))
        self.store = Store(root / "listening.sqlite3")
        self.addCleanup(self.store.close)
        self.plan = dict(config=dict(default_plan("plan_3", "room"), enabled=True,
                                    playlist_uri="library://playlist/1"), progress={})
        self.start = "2026-11-09T18:00:00+00:00"

    def blocked(self, stamp):
        now = datetime.fromisoformat("2026-11-09T" + stamp + "+00:00")
        self.store.set("plan:plan_3", self.plan)
        with patch.object(pre_upgrade, "datetime", wraps=datetime) as clock:
            clock.now.return_value = now
            try:
                pre_upgrade.pre_upgrade(self.path, check_only=True)
            except SystemExit as busy:
                self.assertEqual(busy.code, 75)
                return True
        return False

    def test_imminent_and_consumed(self):
        self.assertFalse(self.blocked("17:54:59"))
        self.assertTrue(self.blocked("17:55:00"))
        self.assertTrue(self.blocked("17:59:59"))
        self.plan["last_schedule"] = self.start
        self.assertFalse(self.blocked("18:01:00"))
        self.assertFalse(self.blocked("18:30:00"))

    def test_unconsumed_and_deferred(self):
        # Baseline mismatch with due_start. Phase 3.2 closes these three gaps.
        self.assertFalse(self.blocked("18:00:00"))
        self.assertFalse(self.blocked("18:00:29"))
        self.plan.update(last_schedule=self.start, daily=dict(
            date="2026-11-09", scheduled_pending=True, pending_start=self.start))
        self.assertFalse(self.blocked("18:31:00"))

    def test_skip_and_recovery(self):
        self.plan["skipped_date"] = "2026-11-09"
        self.assertFalse(self.blocked("17:59:59"))
        self.store.set("engine:active", {"plan_id": "plan_3"})
        self.assertTrue(self.blocked("17:59:59"))
