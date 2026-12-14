"""Phase 3 concurrency contracts using simulated outputs and explicit interleavings."""
import asyncio
from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace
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

    async def stall_validation(self, operation):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.audio.playlist_tracks

        async def tracks(uri):
            if uri == self.other["uri"]:
                entered.set()
                await release.wait()
                return await original(self.config["playlist_uri"])
            return await original(uri)

        async def devices():
            return [dict(player_id="room", available=True)]

        self.audio.playlist_tracks = tracks
        self.audio.players = devices
        settings = dict(self.config, playlist_uri=self.other["uri"])
        request = (self.engine.create_plan("plan_" + "b" * 32, settings) if operation == "create"
                   else self.engine.save_plan("plan_2", config=settings))
        task = asyncio.create_task(request)
        await asyncio.wait_for(entered.wait(), 2)
        return task, release

    async def test_due_during_create_validation(self):
        await self.engine.save_plan("plan_3", config=dict(self.config, enabled=True))
        self.clock.advance(600)
        creation, release = await self.stall_validation("create")
        tick = asyncio.create_task(self.engine.tick())
        try:
            await asyncio.sleep(0)
            await asyncio.wait_for(tick, 2)
            self.clock.advance(65)
        finally:
            release.set()
            await creation
        await tick
        self.assertEqual(self.engine.get_plan("plan_3")["playback_state"], "Playing")
        self.assertTrue(self.engine.get_plan("plan_3")["last_schedule"])

    async def test_create_rejects_completed_concurrent_delete(self):
        detail = await self.library.detail(self.other["uri"])
        creation, release = await self.stall_validation("create")
        try:
            await asyncio.wait_for(self.library.delete(detail), 2)
        finally:
            release.set()
        with self.assertRaisesRegex(ValueError, "playlist cannot be checked"):
            await creation
        self.assertNotIn("plan_" + "b" * 32, self.engine._plans)

    async def test_same_creation_id_converges_after_out_of_order_reads(self):
        creation, release = await self.stall_validation("create")
        plan_id = "plan_" + "b" * 32
        settings = dict(self.config, playlist_uri=self.other["uri"])
        replacement = FakeMA()
        replacement.playlists[self.other["uri"]] = replacement.playlists[self.config["playlist_uri"]]
        self.audio.playlist_tracks = replacement.playlist_tracks
        try:
            earlier = await asyncio.wait_for(self.engine.create_plan(plan_id, settings), 2)
        finally:
            release.set()
        self.assertEqual((await creation)["revision"], earlier["revision"])
        self.assertEqual(self.engine._plans[plan_id]["revision"], 0)
        with self.assertRaisesRegex(ValueError, "already exists"):
            await self.engine.create_plan(plan_id, dict(settings, name="conflicting retry"))

    async def test_rename_and_rebuild_during_read_invalidates_old_snapshot(self):
        self.library.importer = SimpleNamespace(provider_id="files")
        detail = await self.library.detail(self.other["uri"])
        save, release = await self.stall_validation("save")
        try:
            await asyncio.wait_for(self.library.save({
                "operation_id": "a" * 32, "name": "Updated", "uri": detail["uri"],
                "revision": detail["revision"], "tracks": [{"uri": "library://track/1"}]}), 2)
        finally:
            release.set()
        with self.assertRaisesRegex(ValueError, "playlist cannot be checked"):
            await save
        self.assertEqual((await self.library.detail(self.other["uri"]))["name"], "Updated")
        self.assertFalse(self.engine._plans["plan_2"]["config"]["playlist_uri"])

    async def test_cancel_create_releases_ticket(self):
        creation, _ = await self.stall_validation("create")
        creation.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await creation
        self.assertEqual(self.engine._validations, {})

    async def test_pause_during_save_validation(self):
        await self.engine.save_plan("plan_3", config=self.config)
        await self.engine.command("plan_3", "play")
        save, release = await self.stall_validation("save")
        pause = asyncio.create_task(self.engine.command("plan_3", "pause"))
        try:
            await asyncio.sleep(0)
            await asyncio.wait_for(pause, 2)
            self.clock.advance(30)
        finally:
            release.set()
            await save
        await pause
        self.assertEqual(self.engine.get_plan("plan_3")["playback_state"], "Paused")

    async def test_concurrent_draft_beats_slow_save_even_without_expected_revision(self):
        save, release = await self.stall_validation("save")
        try:
            await asyncio.wait_for(self.engine.update_draft("plan_2", "name", "Updated"), 2)
        finally:
            release.set()
        with self.assertRaisesRegex(ValueError, "changed on another device"):
            await save
        state = self.engine._plans["plan_2"]
        self.assertEqual(state["draft"]["name"], "Updated")
        self.assertFalse(state["error"])
        self.assertFalse(state["config"]["playlist_uri"])

    async def test_save_invalidated_by_library_write(self):
        save, release = await self.stall_validation("save")
        try:
            await asyncio.wait_for(self.library.delete(await self.library.detail(self.other["uri"])), 2)
        finally:
            release.set()
        with self.assertRaisesRegex(ValueError, "playlist cannot be checked"):
            await save
        self.assertFalse(self.engine._plans["plan_2"]["config"]["playlist_uri"])

    async def stall_delete(self):
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.catalog.call

        reads = 0

        async def stall(command, args):
            nonlocal reads
            if command == "music/playlists/get":
                reads += 1
            if reads == 2:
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
            await asyncio.wait_for(pause, 2)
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
            await asyncio.wait_for(tick, 2)
            self.assertEqual(self.engine.get_plan("plan_3")["playback_state"], "Playing")
            self.clock.advance(65)
        finally:
            release.set()
            with self.assertRaises(TimeoutError):
                await deletion
        await tick
        self.assertEqual(self.engine.get_plan("plan_3")["playback_state"], "Playing")
        self.assertEqual(self.clock.now.second, 5)

    async def test_delete_blocks_new_aliases_until_cancelled(self):
        detail = await self.library.detail(self.other["uri"])
        entered, release = asyncio.Event(), asyncio.Event()
        original = self.catalog.call

        async def stall(command, args):
            if command == "music/library/remove_item":
                entered.set()
                await release.wait()
            return await original(command, args)

        self.catalog.call = stall
        deletion = asyncio.create_task(self.library.delete(detail))
        await asyncio.wait_for(entered.wait(), 2)
        alias = dict(self.config, playlist_uri="builtin://playlist/2")
        try:
            for action in (
                lambda: self.engine.update_draft("plan_3", "playlist_uri", detail["uri"]),
                lambda: self.engine.save_plan("plan_3", config=alias),
                lambda: self.engine.create_plan("plan_" + "a" * 32, alias),
            ):
                with self.assertRaisesRegex(ValueError, "playlist cannot be checked"):
                    await asyncio.wait_for(action(), 2)
        finally:
            deletion.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await deletion
        self.assertFalse(self.engine._library_keys)
        with self.assertRaisesRegex(LibraryProblem, "delete_unconfirmed"):
            await asyncio.wait_for(self.library.delete(detail), 2)

    async def test_lost_delete_reply_is_verified_without_replay(self):
        detail = await self.library.detail(self.other["uri"])
        original = self.catalog.call

        async def lost(command, args):
            result = await original(command, args)
            if command == "music/library/remove_item":
                raise TimeoutError()
            return result

        self.catalog.call = lost
        with self.assertRaises(TimeoutError):
            await self.library.delete(detail)
        restarted = Library(self.catalog, None, self.engine, self.store, self.catalog.catalog)
        self.assertEqual(await restarted.delete(detail), {"deleted": True})
        self.assertEqual(sum(cmd == "music/library/remove_item" for cmd, _ in self.catalog.calls), 1)

    async def test_same_playlist_defers_instead_of_losing_due_window(self):
        await self.engine.save_plan("plan_3", config=dict(self.config, enabled=True))
        self.clock.advance(600)
        async with self.engine.library_operation("save", {("library", "1")}):
            await self.engine.tick()
            self.assertTrue(self.engine._plans["plan_3"]["daily"]["scheduled_pending"])
            self.clock.advance(65)
        await self.engine.tick()
        self.assertEqual(self.engine.get_plan("plan_3")["playback_state"], "Playing")

    async def test_estimate_takes_one_detached_snapshot(self):
        await self.engine.save_plan("plan_3", config=self.config)
        state, as_of = self.engine.estimate_snapshot("plan_3")
        self.clock.advance(600)
        await self.engine.save_plan("plan_3", config=dict(self.config, name="New"))
        self.assertNotEqual(state["config"]["name"], "New")
        self.assertNotEqual(as_of, self.clock.now)
        state["config"]["days"]["mon"]["minutes"] = 12
        self.assertEqual(self.engine.estimate_snapshot("plan_3")[0]["config"]["days"]["mon"]["minutes"], 1)

    async def test_queued_alias_survives_plan_edit(self):
        state = self.engine._plans["plan_3"]
        state["daily"].update(scheduled_pending=True,
                              pending_config={"playlist_uri": "files://playlist/folder%2Fsongs.m3u"})
        item = dict(uri="library://playlist/9", provider_mappings=[
            dict(provider_instance="files", item_id="folder/songs.m3u")])
        self.assertEqual(self.library.references(item), [state["config"]["name"]])
        state["daily"]["scheduled_pending"] = False
        self.assertEqual(self.library.references(item), [])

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
        self.assertTrue(self.blocked("18:00:00"))
        self.assertTrue(self.blocked("18:00:29"))
        self.plan.update(last_schedule=self.start, daily=dict(
            date="2026-11-09", scheduled_pending=True, pending_start=self.start))
        self.assertTrue(self.blocked("18:31:00"))

    def test_skip_and_recovery(self):
        self.plan["skipped_date"] = "2026-11-09"
        self.assertFalse(self.blocked("17:59:59"))
        self.store.set("engine:active", {"plan_id": "plan_3"})
        self.assertTrue(self.blocked("17:59:59"))

    def test_hold_budget_and_disabled_starts(self):
        self.store.set("engine:automatic_hold", self.start)
        self.assertFalse(self.blocked("18:01:00"))
        self.store.set("engine:automatic_hold", None)
        self.plan["daily"] = dict(date="2026-11-09", initialized=True, played_seconds=60,
                                  target_seconds=60, scheduled_pending=True)
        self.assertFalse(self.blocked("18:01:00"))
        self.plan["daily"]["date"] = "2026-11-08"
        self.assertTrue(self.blocked("18:01:00"))
        self.assertFalse(self.blocked("19:00:00"))
        for change in (dict(archived=True), dict(progress=dict(completed=True))):
            with patch.dict(self.plan, change):
                self.assertFalse(self.blocked("18:01:00"))
        self.plan["config"]["days"]["mon"]["enabled"] = False
        self.assertFalse(self.blocked("18:01:00"))

    def test_next_day_and_dst(self):
        from listening.upgrade_policy import upgrade_block_reason
        zone = ZoneInfo("America/New_York")
        rule = self.plan["config"]["days"]["sun"]
        rule.update(enabled=True, start="00:01")
        self.assertEqual(upgrade_block_reason(self.plan, datetime(2026, 3, 7, 23, 56, tzinfo=zone)), "imminent")
        rule.update(start="02:00")
        self.assertIsNone(upgrade_block_reason(self.plan, datetime(2026, 3, 8, 1, 58, tzinfo=zone)))
        rule.update(start="01:15")
        for fold, expected in ((0, "due"), (1, None)):
            now = datetime(2026, 11, 1, 1, 16, tzinfo=zone, fold=fold)
            self.assertEqual(upgrade_block_reason(self.plan, now), expected)

    def test_old_image_without_policy(self):
        import runpy
        import sys
        with patch.dict(sys.modules, {"listening.upgrade_policy": None}):
            legacy = runpy.run_path(pre_upgrade.__file__)["upgrade_block_reason"]
        with patch.object(pre_upgrade, "upgrade_block_reason", legacy):
            self.assertTrue(self.blocked("18:00:00"))
            self.assertFalse(self.blocked("18:31:00"))
            self.plan.update(last_schedule=self.start, daily=dict(date="2026-11-09", scheduled_pending=True))
            self.assertTrue(self.blocked("18:31:00"))
