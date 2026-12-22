"""Private rehearsal only. No local launch jobs, real Docker or audio."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

if sys.platform == "win32":
    raise unittest.SkipTest("Mac rehearsal")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import native_migration as move
from listening.engine import Engine
from listening.store import Store
from test_engine import FakeMA, ListeningClock


class HandoffTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.old, self.dest = base / "old", base / "preview"
        self.audio = self.old / "audio"
        self.audio.mkdir(parents=True)
        (self.audio / "story.mp3").write_bytes(b"fixture")
        self.data = self.old / "data"
        self.data.mkdir()
        self.cfg = dict(auth_mode="local", provider_id="builtin", public_url="http://127.0.0.1:50001",
                        ma_url="http://host.docker.internal:8095", ma_token="lab-token",
                        data_dir="/data", audio_root="/media/english", port=8098, timezone="Asia/Singapore")
        move.write(self.data / "config.json", self.cfg)
        move.write(self.data / move.BINDING, dict(client_id="speaker", name="Test"))
        move.write(self.old / "settings.json", dict(ma_host_url="http://127.0.0.1:8095", family_wifi=False))
        self.backend = Mock()
        self.backend.inspect.return_value = dict(id="test", running=True, restart="unless-stopped")
        self.clock = ListeningClock(ZoneInfo("Asia/Singapore"))
        now = self.enterContext(patch.object(move, "datetime"))
        now.now.side_effect = lambda zone: self.clock.now
        self.ma = FakeMA()
        store, engine = self.engine(self.data)
        store.set(move.ACCOUNT_KEY, dict(id="family"))
        store.set(move.SESSION_PREFIX + "token", {"id": "old"})
        store.set(move.HEARTBEAT, 100)
        with store.write_transaction() as db:
            db.execute("INSERT INTO listening_history VALUES('2026-11-08', 'plan_3', 90, 7)")
        cfg = engine.get_plan("plan_3")["config"]
        cfg.update(enabled=True, playlist_uri="library://playlist/1", announcements=True, page_language="zh")
        await engine.save_plan("plan_3", config=cfg)
        self.plan = store.get("plan:plan_3")
        self.plan["progress"]["position"] = 7
        store.set("plan:plan_3", self.plan)
        store.close()

    def engine(self, path):
        store = Store(path / move.DB)
        self.addCleanup(store.close)
        return store, Engine(store, self.ma, "speaker", timezone="Asia/Singapore",
                             now=lambda: self.clock.now, monotonic=lambda: self.clock.mono,
                             plan_management=True)

    def migrate(self):
        move.migrate(self.old, self.dest, docker_ma=True, backend=self.backend)

    def rollback(self):
        move.rollback(self.old, self.dest, backend=self.backend)

    async def test_trial_fence_authorization_and_recover_retirement(self):
        from cuckoocue.native import require_active
        self.migrate()
        with self.assertRaises(ValueError):
            require_active(self.dest)
        with self.assertRaises(ValueError):
            move.migrate(self.old, self.dest.with_name("second"), docker_ma=True, backend=self.backend)
        self.assertEqual(move.trial(self.old, self.dest, backend=self.backend)["phase"], "trial")
        self.assertEqual(self.ma.serial, 0)
        with self.assertRaises(ValueError):
            require_active(self.dest)
        real = move.checkpoint
        def crash(path, value):
            if path.name == "activation.json":
                raise InterruptedError()
            real(path, value)
        with patch.object(move, "checkpoint", crash), self.assertRaises(InterruptedError):
            move.trial(self.old, self.dest, backend=self.backend, authorize=True)
        with self.assertRaises(ValueError):
            require_active(self.dest)
        for _ in range(2):
            move.trial(self.old, self.dest, backend=self.backend, authorize=True)
            require_active(self.dest)
        self.backend.restore.side_effect = [InterruptedError(), None]
        with self.assertRaises(InterruptedError):
            self.rollback()
        with self.assertRaises(ValueError):
            require_active(self.dest)
        self.rollback()
        self.rollback()
        self.assertEqual(self.backend.restore.call_count, 2)

    async def test_interrupted_parking_recover_without_a_second_copy(self):
        self.backend.suspend.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.migrate()
        self.assertFalse(self.dest.exists())
        with self.assertRaises(ValueError):
            self.migrate()
        self.rollback()
        self.backend.restore.assert_called_once()
        self.assertFalse((self.old / "handoff.json").exists())

    async def test_account_progress_media_and_cold_rollback(self):
        self.migrate()
        cfg = move.read(self.dest / "config.json")
        self.assertEqual(cfg["ma_url"], "http://127.0.0.1:8095")
        self.assertEqual(cfg["announcement_base_url"], "http://host.docker.internal:50001")
        self.assertEqual(cfg["port"], 50001)
        self.assertNotIn("data_dir", cfg)
        store, _ = self.engine(self.dest)
        self.assertEqual(store.get("plan:plan_3"), self.plan)
        self.assertEqual(store.get(move.ACCOUNT_KEY)["id"], "family")
        self.assertIsNone(store.get(move.SESSION_PREFIX + "token"))
        self.assertIsNone(store.get(move.HEARTBEAT))
        self.assertEqual(move.read_binding(self.dest / move.BINDING)["client_id"], "speaker")
        self.assertEqual((self.dest / "audio/story.mp3").read_bytes(), b"fixture")
        with move.readonly(self.dest) as db:
            self.assertEqual(db.execute("SELECT scheduled,manual FROM listening_history").fetchone(), (90, 7))
        store.close()
        with move.ownership(self.dest), self.assertRaises(BlockingIOError):
            self.rollback()
        self.rollback()
        self.backend.restore.assert_called_once_with(self.backend.inspect.return_value)
        self.assertFalse((self.dest / "config.json").exists())
        self.assertEqual(move.read(self.data / "config.json"), self.cfg)

    async def test_one_due_start_then_progress_prevents_rollback(self):
        self.migrate()
        store, engine = self.engine(self.dest)
        self.clock.advance(600)
        await engine.tick()
        await engine.tick()
        self.assertEqual(self.ma.serial, 1)
        self.assertEqual(self.ma.announcements, [("speaker", "zh", "start")])
        await engine.command("plan_3", "pause")
        await engine.close()
        store.close()
        with patch.object(move, "log_event") as log, self.assertRaisesRegex(ValueError, "reconciliation"):
            self.rollback()
        log.assert_called_once_with("migration.rollback_blocked", reason="data_changed")
        self.backend.restore.assert_not_called()
        with move.readonly(self.data) as db:
            self.assertEqual(json.loads(db.execute("SELECT value FROM state WHERE key='plan:plan_3'").fetchone()[0]), self.plan)

    async def test_refuse_busy_managed_pending_and_near_start(self):
        manifest = self.old / "managed-ma.json"
        manifest.touch()
        with self.assertRaises(ValueError):
            self.migrate()
        manifest.unlink()
        store = Store(self.data / move.DB)
        try:
            for key, value in ((move.JOB, {"phase": "needs_help"}), (move.JOB, {"phase": "switching"}),
                               ("engine:active", {"plan_id": "plan_3"})):
                store.set(key, value)
                with self.assertRaises(ValueError):
                    self.migrate()
                store.delete(key)
        finally:
            store.close()
        self.clock.advance(480)
        with self.assertRaises(ValueError):
            self.migrate()
        self.backend.suspend.assert_not_called()

    async def test_copy_failure_restores_original_and_blocks_unsafe_media(self):
        (self.audio / "link").symlink_to(self.data / "config.json")
        with self.assertRaises(ValueError):
            self.migrate()
        self.assertFalse(self.dest.exists())
        self.backend.restore.assert_called_once()

    async def test_media_change_and_existing_destination(self):
        self.migrate()
        with self.assertRaises(ValueError):
            self.migrate()
        (self.audio / "story.mp3").write_bytes(b"new")
        with self.assertRaises(ValueError):
            self.rollback()
        self.backend.restore.assert_not_called()


class LoginJobTests(unittest.TestCase):
    def test_exact_jobs_park_restore_and_change_detection(self):
        jobs = move.LoginJobs("el-mac-fixture")
        jobs.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        loaded = {jobs.prefix, jobs.prefix + ".update"}
        def change(args, **kwargs):
            if args[1] == "bootout":
                loaded.remove(args[2].split("/")[-1])
            else:
                loaded.add(args[3].stem)
        for label in loaded:
            jobs.path(label).write_bytes(move.plistlib.dumps({"Label": label}))
        with patch.object(jobs, "loaded", side_effect=lambda: loaded.copy()), patch.object(
                move.subprocess, "run", side_effect=change):
            state = jobs.snapshot()
            jobs.park(state)
            self.assertEqual(jobs.snapshot(), {})
            jobs.restore(state)
            self.assertEqual(jobs.snapshot(), state)
            jobs.path(jobs.prefix).write_bytes(move.plistlib.dumps({"Label": jobs.prefix, "other": True}))
            with self.assertRaises(ValueError):
                jobs.park(state)
            self.assertEqual(loaded, set(state))

    def test_wrong_compose_mount_never_stopped(self):
        backend = move.MacContainer(Path("/tmp/lab"))
        responses = ["unix:///tmp/docker.sock", "test", json.dumps([{
            "Id": "test", "Config": {"Labels": {"com.docker.compose.service": "listening-service"}},
            "Mounts": [{"Type": "bind", "Source": "/tmp/other", "Destination": "/data"}]}])]
        with patch.object(backend.jobs, "snapshot", return_value={}), patch.object(
                backend, "docker", side_effect=responses) as docker:
            with self.assertRaises(ValueError):
                backend.suspend({})
            self.assertEqual([call.args[0] for call in docker.call_args_list], ["context", "ps", "inspect"])
