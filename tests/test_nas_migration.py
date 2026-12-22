"""Offline NAS assistant regression tests, using only disposable local data."""
from contextlib import closing
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

if os.name == "posix":
    from tools.nas_migration import launcher, worker, preview
    from listening.store import Store


@unittest.skipUnless(os.name == "posix", "NAS host")
class NasMigration(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.src, self.dest, self.ma = preview.example(self.root)
        self.new = self.dest / "prod"
        self.old_media = self.src / "audio"
        self.new_media = self.new / "audio"

    def operate(self, action, peer=None, guard=lambda: "installation"):
        return worker.run(action, self.src, self.dest, peer or self.old_media, self.ma, guard, lambda _: None)

    def test_backup_restart_conflicting_mount_and_cold_return(self):
        before = worker.snap.fingerprint(self.src / "data", self.old_media)
        self.assertEqual(self.operate("check")["stats"]["days"], 7)
        self.assertFalse(list(self.dest.iterdir()))
        self.assertEqual(self.operate("prepare")["stage"], "ready")
        self.assertEqual(self.operate("check")["stage"], "ready")
        with self.assertRaisesRegex(worker.Blocked, "mount"):
            self.operate("activate")
        self.assertFalse((self.new / "data" / worker.MARK).exists())
        self.assertEqual(self.operate("activate", self.new_media)["stage"], "active")
        with self.assertRaisesRegex(worker.Blocked, "mount"):
            self.operate("rollback", self.new_media)
        self.assertEqual(self.operate("rollback")["stage"], "retired")
        self.assertTrue((self.new / "data/.retired").is_dir())
        for base in (self.src, self.new, self.dest / "backup-3x"):
            self.assertEqual(worker.snap.fingerprint(base / "data", base / "audio"), before)
        with self.assertRaises(worker.Blocked):
            self.operate("activate", self.new_media)

    def test_no_loss_on_new_progress(self):
        self.operate("prepare")
        self.operate("activate", self.new_media)
        with closing(Store(self.new / "data" / worker.snap.DB)) as db:
            plan = db.get("plan:1")
            plan["progress"]["position"] += 1
            db.set("plan:1", plan)
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            self.operate("rollback")
        self.assertTrue((self.new / "data" / worker.MARK).is_dir())
        with closing(Store(self.src / "data" / worker.snap.DB)) as old:
            self.assertEqual(old.get("plan:1")["progress"]["position"], 12)

    def test_corrupt_backup_blocks_admission(self):
        self.operate("prepare")
        (self.dest / "backup-3x/audio/example-1.mp3").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            self.operate("activate", self.new_media)

    def test_disabled_provider_and_running_service_block(self):
        self.ma.write_text('{"providers":{}}')
        with self.assertRaisesRegex(worker.Blocked, "provider"):
            self.operate("prepare")
        with self.assertRaisesRegex(worker.Blocked, "running"):
            self.operate("prepare", guard=lambda: "")
        self.assertFalse(list(self.dest.iterdir()))

    def test_source_restarted_after_backup(self):
        with self.assertRaisesRegex(worker.Blocked, "running"):
            self.operate("prepare", guard=Mock(side_effect=["installation", "other"]))
        self.assertFalse(self.new.exists())
        self.assertEqual(self.operate("prepare")["stage"], "ready")

    def test_locked_and_nonempty_targets(self):
        self.new.mkdir()
        with self.assertRaises(worker.Blocked):
            self.operate("prepare")
        self.assertFalse(list(self.new.iterdir()))

    def test_wal_included_and_links_rejected(self):
        target = self.root / "tmp"
        target.mkdir()
        with closing(Store(self.src / "data" / worker.snap.DB)) as db:
            db._connection.execute("PRAGMA journal_mode=WAL")
            db.set("probe", 123)
            worker.cold_data(self.src / "data", target)
            self.assertTrue((target / (worker.snap.DB + "-wal")).exists())
            with worker.snap.readonly(target) as temp:
                self.assertEqual(temp.execute("SELECT value FROM state WHERE key='probe'").fetchone()[0], "123")
        (target / "config.json").unlink()
        (target / "config.json").symlink_to(self.src / "data/config.json")
        with self.assertRaises(worker.Blocked):
            worker.cold_data(target)

    def test_busy_duplicate_and_wrong_order(self):
        w = launcher.Wizard(Mock(), {})
        self.assertFalse(w.start("prepare"))
        w.state.update(busy=True, step="initial")
        self.assertFalse(w.start("prepare"))
        w.run.assert_not_called()

    def test_origin_and_session_required(self):
        w = launcher.Wizard(Mock(), {})
        with launcher.serve(w) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for headers in ({"Origin": server.origin}, {"Origin": "https://example.org",
                                                            "X-Wizard": server.link.split("#")[1]}):
                    with closing(HTTPConnection(server.address, timeout=3)) as c:
                        c.request("POST", "/check", headers=headers)
                        self.assertEqual(c.getresponse().status, 403)
                w.run.assert_not_called()
            finally:
                server.shutdown()
                thread.join()

    def test_stage_recovery_requires_valid_receipt(self):
        self.operate("prepare")
        (self.new / "migration.json").unlink()
        with self.assertRaisesRegex(worker.Blocked, "changed"):
            self.operate("check")

    def test_block_running_updater_by_project_and_by_name(self):
        profile = json.loads((launcher.HERE / "example.json").read_text())
        profile["image"] = "sha256:" + "1" * 64
        with patch.object(launcher, "bundle", return_value=b""):
            adapter = launcher.Remote(profile)
        for listing in ("cc-trial-3|restarting|other", "something|running|cc-trial-new"):
            adapter.read = Mock(return_value=listing)
            with self.assertRaisesRegex(launcher.Stop, "running"):
                adapter.check()
        with self.assertRaises(ValueError):
            launcher.validate(dict(profile, root=profile["data"] + "/migration"))

    def test_source_playback_and_pending_upload(self):
        with closing(Store(self.src / "data" / worker.snap.DB)) as db:
            db.set("engine:active", "plan:1")
        with self.assertRaisesRegex(ValueError, "pending"):
            self.operate("prepare")
        uploads = self.src / "data/uploads"
        uploads.mkdir()
        (uploads / "track").write_bytes(b"new")
        with self.assertRaisesRegex(worker.Blocked, "busy"):
            worker.cold_data(self.src / "data")


@unittest.skipUnless(os.name == "posix", "SSH controller")
class AutomaticCutover(unittest.TestCase):
    def setUp(self):
        from contextlib import nullcontext
        from tools.nas_migration.transaction import migrate
        self.host = h = Mock()
        self.go = lambda action: migrate(h, action, lambda _: None)
        self.record = {}
        h.lock.return_value = nullcontext()
        h.load.side_effect = lambda: self.record.copy()
        h.inspect.side_effect = lambda: {"stats": {"plans": 4}}
        h.review = h.inspect()
        from tools.nas_migration.manager import Manager
        h.fail.side_effect = Manager.fail
        h.worker.side_effect = self.worker
        self.state = "initial"

        def persist(entry, stage):
            entry.update(stage=stage)
            self.record.update(entry)
        h.save.side_effect = persist

    def worker(self, action, progress):
        self.state = {"prepare": "ready", "activate": "active", "rollback": "retired"}.get(action, self.state)
        return dict(stage=self.state, stats={"plans": 4})

    def test_check_cannot_stop_and_confirmation_rechecks(self):
        self.assertEqual(self.go("check")["stage"], "initial")
        self.host.review = {"stats": {"plans": 3}}
        with self.assertRaisesRegex(launcher.Stop, "changed"):
            self.go("prepare")
        self.host.park.assert_not_called()
        self.host.save.assert_not_called()

    def test_success_then_deliberate_return(self):
        h = self.host
        self.assertEqual(self.go("prepare")["stage"], "active")
        self.assertEqual(self.go("check")["stage"], "active")
        h.park.assert_called_once_with(False)
        h.start.assert_called_once_with(True)
        self.assertEqual(self.go("rollback")["stage"], "retired")
        h.park.assert_called_with(True)
        h.start.assert_called_with(False)
        h.verify.assert_called_with(False)
        self.assertEqual(self.state, "retired")

    def test_new_writes_never_rollback_over_newer_progress(self):
        self.go("prepare")
        self.host.worker.side_effect = launcher.Stop("changed")
        with self.assertRaisesRegex(launcher.Stop, "recovery"):
            self.go("rollback")
        self.assertEqual(self.record["stage"], "stopping")
        self.host.start.assert_called_once_with(True)
        self.assertEqual(self.host.mount.call_count, 1)

    def test_error_in_directory_setup_does_not_switch_audio(self):
        self.host.workspace.side_effect = PermissionError()
        self.assertEqual(self.go("prepare")["stage"], "retired")
        self.host.mount.assert_not_called()
        self.host.start.assert_called_once_with(False)

    def test_bad_health_rolls_back(self):
        self.host.verify.side_effect = [OSError(), None]
        self.assertEqual(self.go("prepare")["stage"], "retired")
        self.assertEqual(self.state, "retired")
        self.host.start.assert_called_with(False)

    def test_interrupt_after_remount_retries_restore(self):
        self.host.mount.side_effect = [SystemExit(), OSError(), None]
        with self.assertRaises(SystemExit):
            self.go("prepare")
        self.assertEqual(self.record["stage"], "switching")
        with self.assertRaisesRegex(launcher.Stop, "recovery"):
            self.go("check")
        self.host.start.assert_not_called()
        self.assertEqual(self.go("check")["stage"], "retired")
        self.host.start.assert_called_once_with(False)

    def test_only_one_ma_mount_can_change(self):
        from tools.nas_migration.manager import mount_edit
        model = {"services": {s: {"volumes": [dict(source="/old", target="/media/english", type="bind")]}
                              for s in ("other", "ma")}}
        original = json.dumps(model)
        result = json.loads(mount_edit(original, "/old", "/new", "ma", json.loads))
        self.assertEqual(result["services"]["other"], model["services"]["other"])
        self.assertEqual(result["services"]["ma"]["volumes"][0]["source"], "/new")
        with self.assertRaisesRegex(launcher.Stop, "mount"):
            mount_edit(original, "/old", "/new", "ma", lambda text: json.loads(text.replace("/new", "/old")))

    def test_shared_compose_variable_changes_only_ma_audio_source(self):
        from tools.nas_migration.manager import mount_edit
        variable = "${AUDIO_DIR}"
        original = ('    source: ${AUDIO_DIR}\n'
                    '    source: "${AUDIO_DIR}"  # MA library\n')

        def resolve(text):
            services = {}
            for name, line in zip(("other", "ma"), text.splitlines()):
                path = line.split()[1].strip("\"'").replace(variable, "/old")
                services[name] = {"volumes": [dict(source=path, target="/media/english", type="bind")]}
            return {"services": services}

        for quote in ('"', "'", ""):
            text = original.replace('"', quote)
            changed = mount_edit(text, "/old", "/new", "ma", resolve)
            self.assertEqual(changed, "/new".join(text.rsplit(variable, 1)))

    def test_shared_anchor_cannot_redirect_both_services(self):
        from tools.nas_migration.manager import mount_edit

        def resolve(text):
            path = text.split()[1].replace("${AUDIO_DIR}", "/old")
            return {"services": {name: {"volumes": [dict(source=path, target="/media/english", type="bind")]}
                                 for name in ("ma", "other")}}

        with self.assertRaisesRegex(launcher.Stop, "mount"):
            mount_edit("    source: ${AUDIO_DIR}\n", "/old", "/new", "ma", resolve)

    def test_supervisor_stops_before_its_runtime_and_restarts_alone(self):
        from tools.nas_migration.manager import Manager
        h = Mock()
        h.load.return_value = {"source": "running", "music": "peer"}
        h.p = {"audio": "/audio"}
        h.music.return_value = {"Id": "peer"}
        h.app.side_effect = [{"Id": "running"}, None]
        h.updater.return_value = {"State": {"Running": True}, "Id": "updater"}
        Manager.park(h, False)
        h.run.assert_called_once_with("stop", "-t", "65", "updater", timeout=85)
        h.worker.parked.assert_called_once()
        h.app.side_effect = [None]
        h.updater.side_effect = [None, {"State": {"Running": False}, "Id": "updater"}]
        Manager.start(h, False)
        h.run.assert_called_with("start", "updater")

    def test_other_updater_prevents_dual_scheduling(self):
        from tools.nas_migration.manager import Manager
        h = Mock()
        h.app.return_value = None
        h.updater.return_value = {"State": {"Running": True}}
        with self.assertRaisesRegex(launcher.Stop, "changed"):
            Manager.start(h, True)
        h.run.assert_not_called()

    def test_lab_refuses_unrelated_paths_or_projects(self):
        from tools.nas_migration.manager import Manager
        profile = json.loads((launcher.HERE / "example.json").read_text())
        profile.update(image="sha256:"+"1"*64, target_image="sha256:"+"2"*64)
        with patch.object(launcher, "bundle", return_value=b""):
            Manager(profile)
            for change in (dict(root="/srv/live/migration"), dict(ma="other"),
                           dict(ma_project="other"), dict(control=profile["data"]+"/events")):
                with self.assertRaises(launcher.Stop):
                    Manager(dict(profile, **change))

    def test_managed_installation_needs_a_new_heartbeat_on_the_nas(self):
        from tools.nas_migration.manager import Manager, HEARTBEAT
        host = Mock()
        host.run.side_effect = ["105 104", "107 104", "110 109"]
        with patch("tools.nas_migration.manager.time.sleep"):
            Manager.wait_for_worker(host, {"Id": "server"})
        self.assertEqual(host.run.call_count, 3)
        host.run.assert_called_with("exec", "server", "python", "-IBc", HEARTBEAT, timeout=10)
        self.assertIn("mode=ro", HEARTBEAT)

    def test_running_supervisor_without_renewal_cannot_pass(self):
        from tools.nas_migration.manager import Manager
        for sample in ("110 109", "110 0", "110 120", "110 110"):
            host = Mock()
            host.run.return_value = sample
            with patch("tools.nas_migration.manager.time.sleep"), self.assertRaisesRegex(launcher.Stop, "health"):
                Manager.wait_for_worker(host, {"Id": "server"})
