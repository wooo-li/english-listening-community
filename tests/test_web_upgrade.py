import hashlib
import io
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from listening import upgrade
from listening.store import Store


class UpgradeTests(unittest.IsolatedAsyncioTestCase):
    def test_only_live_nonpaired_5x_servers_need_launcher_setup(self):
        with tempfile.TemporaryDirectory() as temp, closing(Store(Path(temp) / "test.sqlite3")) as store:
            native = Mock(paired=False, legacy_launcher=True)
            native.available.return_value = True
            with patch.object(upgrade, "__version__", "5.1.1"):
                for system, guide in (("win32", "windows"), ("darwin", "mac"), ("linux", "linux")):
                    with patch.object(upgrade.sys, "platform", system):
                        self.assertEqual(upgrade.snapshot(store, native)["launcher_setup"], guide)
                native.available.return_value = False
                self.assertNotIn("launcher_setup", upgrade.snapshot(store, native))
                native.available.return_value = True
                native.legacy_launcher = False
                self.assertNotIn("launcher_setup", upgrade.snapshot(store, native))
                native.paired = True
                self.assertEqual(upgrade.snapshot(store, native)["updater"], "5.1.1")
                self.assertNotIn("launcher_setup", upgrade.snapshot(store, native))
                self.assertNotIn("launcher_setup", upgrade.snapshot(store, upgrade.NoNativeChannel()))
            native.paired, native.legacy_launcher = False, True
            for version in ("3.0.13", "5.0.1", "5.1.0rc1", "5.2.0.dev0"):
                with patch.object(upgrade, "__version__", version):
                    self.assertNotIn("launcher_setup", upgrade.snapshot(store, native))

    @patch.object(upgrade, "__version__", "5.1.1")
    def test_container_requires_live_legacy_worker_and_matching_completed_update(self):
        with tempfile.TemporaryDirectory() as temp, closing(Store(Path(temp) / "test.sqlite3")) as store:
            store.set(upgrade.HEARTBEAT, upgrade.time.time())
            self.assertNotIn("launcher_setup", upgrade.snapshot(store))
            for version, phase in (("5.0.1", "done"), ("5.1.1", "switching"), ("5.1.1", "rolled_back")):
                store.set(upgrade.JOB, dict(id="test", version=version, phase=phase))
                self.assertNotIn("launcher_setup", upgrade.snapshot(store))
            store.set(upgrade.JOB, dict(id="test", version="5.1.1", phase="done"))
            self.assertEqual(upgrade.snapshot(store)["launcher_setup"], "container")
            store.set(upgrade.HEARTBEAT, upgrade.time.time()-120)
            self.assertNotIn("launcher_setup", upgrade.snapshot(store))
            upgrade.exchange(store, {"updater": "5.1.1"})
            self.assertNotIn("launcher_setup", upgrade.snapshot(store))
            self.assertEqual(upgrade.snapshot(store)["updater"], "5.1.1")

    async def test_worker_required_and_duplicate_clicks(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp) / "test.sqlite3")
            app = web.Application()
            app["store"] = store
            app.router.add_post("/upgrade", upgrade.start)
            async with TestClient(TestServer(app)) as client:
                async def start(version):
                    return await client.post("/upgrade", json={"version": version})
                self.assertEqual((await start("3.10.1")).status, 409)
                self.assertEqual((await start("other/image:latest")).status, 400)
                store.set(upgrade.HEARTBEAT, upgrade.time.time())
                self.assertEqual((await start("1.0.0")).status, 409)
                self.assertEqual((await start("5.0.0")).status, 409)
                self.assertIsNone(store.get(upgrade.JOB))
                first = await (await start("3.99.1")).json()
                second = await (await start("3.99.2")).json()
                self.assertEqual(first["job"]["phase"], "queued")
                self.assertEqual(first["job"], second["job"])
            store.close()

    def test_only_a_verified_official_digest_is_accepted(self):
        from tools import compose_update_worker as worker
        kit = "CuckooCue-Compose-3.10.1"
        output = io.BytesIO()
        target = worker.IMAGE + ":3.10.1@sha256:" + "a" * 64
        with ZipFile(output, "w") as files:
            files.writestr(kit + "/release-image.txt", target)
        archive = output.getvalue()
        asset = {"name": kit + ".zip", "digest": "sha256:" + hashlib.sha256(archive).hexdigest()}
        release = {"assets": [asset], "tag_name": "v3.10.1", "draft": False, "prerelease": False}
        def replies():
            return [io.BytesIO(json.dumps(release).encode()), io.BytesIO(archive)]
        with patch.object(worker, "urlopen", side_effect=replies()):
            self.assertEqual(worker.published_target("3.10.1"), target)
        asset["digest"] = "sha256:" + "b" * 64
        with patch.object(worker, "urlopen", side_effect=replies()), self.assertRaises(ValueError):
            worker.published_target("3.10.1")

    def test_preflight_defers_playback_and_imminent_schedules(self):
        from listening.engine import default_plan, new_progress
        from tools.pre_upgrade import pre_upgrade
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "config.json"
            config.write_text(json.dumps({"data_dir": directory, "timezone": "UTC"}))
            store = Store(root / "listening.sqlite3")
            try:
                settings = default_plan("plan_3", "lab")
                plan = {"config": settings, "progress": new_progress(), "session": {"status": "playing"}}
                store.set("plan:plan_3", plan)
                with self.assertRaises(SystemExit) as busy:
                    pre_upgrade(config, check_only=True)
                self.assertEqual(busy.exception.code, 75)
                due = datetime.now(timezone.utc) + timedelta(minutes=3)
                plan["session"] = None
                settings["enabled"] = True
                for day in settings["days"].values():
                    day.update(enabled=True, start=due.strftime("%H:%M"))
                store.set("plan:plan_3", plan)
                with self.assertRaises(SystemExit) as soon:
                    pre_upgrade(config, check_only=True)
                self.assertEqual(soon.exception.code, 75)
                self.assertEqual(list(root.glob("pre-upgrade-*")), [])
            finally:
                store.close()

    def test_wizard_config_uses_same_default_directory_for_backup_as_app(self):
        from listening.config import Config
        from tools.pre_upgrade import pre_upgrade
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "config.json"
            config.write_text(json.dumps({"auth_mode": "local"}))
            Store(root / "listening.sqlite3").close()
            with patch.object(Config, "data_dir", root):
                pre_upgrade(config)
            backup, = root.glob("pre-upgrade-*")
            self.assertEqual((backup / "config.json").read_bytes(), config.read_bytes())
            self.assertTrue((backup / "listening.sqlite3").is_file())

    def test_image_pin_replacement_preserves_launcher_read_permissions(self):
        from tools.compose_update_worker import atomic_write
        with tempfile.TemporaryDirectory() as directory:
            pin = Path(directory) / ".env"
            pin.touch(mode=0o644)
            mode = pin.stat().st_mode
            atomic_write(pin, b"EL_IMAGE=new\n")
            self.assertEqual(pin.stat().st_mode, mode)
            self.assertEqual(pin.read_bytes(), b"EL_IMAGE=new\n")

    def test_worker_restart_during_switch_restores_previous_pin(self):
        from unittest.mock import Mock
        from tools.compose_update_worker import Worker
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "compose.yaml").touch()
            (root / ".env").write_bytes(b"EL_IMAGE=new\n")
            worker = Worker(root)
            (worker.state / "before.env").write_bytes(b"EL_IMAGE=old\n")
            (worker.state / "after.env").write_bytes(worker.env.read_bytes())
            job = {"id": "example", "version": "3.0.7"}
            worker.journal.write_text(json.dumps({"job": job, "old_version": "3.0.6"}))
            worker.replace_service = Mock()
            worker.healthy = Mock(return_value=True)
            worker.report = Mock()
            worker.tick()
            self.assertEqual(worker.env.read_bytes(), b"EL_IMAGE=old\n")
            worker.replace_service.assert_called_once()
            worker.healthy.assert_called_once_with("3.0.6")
            worker.report.assert_called_once_with(job, "rolled_back")
            self.assertFalse(worker.journal.exists())
