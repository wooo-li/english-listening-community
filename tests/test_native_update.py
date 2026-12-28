"""Offline preview channel, cutover ownership and recovery."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

if sys.platform == "win32":
    raise unittest.SkipTest("Mac preview helper")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import native_update as updater
from listening import upgrade
from listening.cutover import ACK, JOB, committed
from listening.store import Store


class UpdateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        from test_installation_identity import provision
        provision(self.root)
        self.store = Store(self.root / "listening.sqlite3")
        self.addCleanup(self.store.close)
        self.job = dict(id="one", attempt="a" * 32, version="5.0.0", phase="switching")
        self.job["committed"] = self.job["attempt"]
        self.store.set(JOB, self.job)
        self.previous = self.root / updater.BINARY
        self.previous.write_bytes(b"old")
        self.key = self.root / "public.pem"
        self.key.write_bytes(b"mock")
        self.enterContext(patch.object(updater, "KEY", self.key))
        self.enterContext(patch.object(updater, "__version__", "5.0.0.dev1"))
        self.updates = updater.NativeUpdates(self.root, enabled=True)

    def offer(self, **values):
        return dict(dict(version="5.0.0", channel="preview", deployment="native", min_launcher=1,
                         expires=4000000000, bytes=7, sha256="c"*64), **values)

    async def test_query_and_install_eligibility_are_separate(self):
        with patch.object(updater, "__version__", "5.0.1"):
            for version, status in [("5.0.2", "new"), ("5.0.1", "current"), ("5.0.0", "ahead")]:
                with patch.object(updater, "manifest", return_value=self.offer(version=version)):
                    body = json.loads((await self.updates.latest(None)).body)
                    self.assertEqual((body["status"], body["latest"]), (status, version))
                    self.assertEqual(self.updates.accepts(version), status == "new")
            with patch.object(updater, "manifest", return_value=self.offer(version="5.0.1", expires=1)):
                self.assertEqual(json.loads((await self.updates.latest(None)).body)["status"], "invalid")
        (self.root / "online.enabled").touch()
        for error, status in [(ConnectionError(), "offline"), (ValueError(), "invalid")]:
            with patch.object(updater.native_feed, "latest", side_effect=error):
                self.assertEqual(json.loads((await self.updates.latest(None)).body)["status"], status)
                self.assertIsNone(self.updates.offer)

    def test_no_implicit_fallback_or_key_rotation(self):
        self.store.set(updater.ACTIVE, ["c"*32, "5.0.0"])
        self.key.unlink()
        serve = Mock()
        with self.assertRaises(ValueError):
            updater.supervise(self.root, serve)
        serve.assert_not_called()
        self.store.delete(updater.ACTIVE)
        self.store.set(JOB, dict(self.job, phase="needs_help"))
        with self.assertRaises(ValueError):
            updater.supervise(self.root, serve)
        self.store.delete(JOB)
        self.key.write_bytes(b"replacement")
        for version, key, protocol in [("5.0.1", "unsigned", "1"), ("5.0.0.dev0", updater.trust(), "1"),
                                        ("5.0.1", updater.trust(), "2")]:
            with self.assertRaises(ValueError):
                updater.reinstall(self.root, version, key, protocol)
        updater.reinstall(self.root, "5.0.1", updater.trust(), "1")

    def test_monotonic_offers_and_no_equivocation(self):
        updater.accept_offer(self.root, self.offer(version="5.1.0"))
        for offer in (self.offer(), self.offer(version="5.1.0", sha256="e"*64),
                      self.offer(version="5.1.1", expires=1)):
            with self.assertRaises(ValueError):
                updater.accept_offer(self.root, offer)
        with patch("native_host.private_json", side_effect=OSError("disk full")), self.assertRaises(OSError):
            updater.accept_offer(self.root, self.offer(version="5.1.2"))
        updater.accept_offer(self.root, self.offer(version="5.1.0"))

    async def test_pinned_offer_and_strict_post(self):
        self.store.delete(JOB)
        app = web.Application()
        app["native_updates"] = self.updates
        app["store"] = self.store
        app.router.add_post("/upgrade", upgrade.start)
        app.router.add_get("/latest", self.updates.latest)
        with patch.object(self.updates, "begin") as begin, patch.object(
                updater, "manifest", return_value=self.offer()):
            async with TestClient(TestServer(app)) as client:
                async def post(**fields):
                    return await client.post("/upgrade", json=fields)
                self.assertEqual((await post(version="5.0.0")).status, 409)
                self.assertTrue((await (await client.get("/latest")).json())["preview"])
                self.assertEqual((await post(version="5.1.0")).status, 409)
                self.assertEqual((await post(version="5.0.0", path="/tmp/other")).status, 409)
                self.assertFalse(begin.called)
                self.assertEqual((await post(version="5.0.0")).status, 202)
                self.assertEqual((await post(version="5.0.0")).status, 202)
                begin.assert_called_once()

    async def test_source_launch_ignores_an_old_docker_heartbeat(self):
        self.store.set(upgrade.HEARTBEAT, upgrade.time.time())
        self.assertTrue(upgrade.snapshot(self.store)["available"])
        channel = upgrade.NoNativeChannel()
        self.assertFalse(upgrade.snapshot(self.store, channel)["available"])
        self.assertTrue(json.loads((await channel.latest(None)).body)["preview"])

    async def test_missing_bundle_does_not_query_public_releases(self):
        result = await self.updates.latest(None)
        self.assertIsNone(json.loads(result.body)["latest"])
        self.key.unlink()
        self.assertFalse(self.updates.available())

    async def test_helper_launch_failure_can_retry(self):
        job = dict(id="test", version="5.0.0", phase="queued")
        self.store.set(JOB, job)
        with patch("asyncio.create_subprocess_exec", side_effect=OSError), patch.object(updater, "log_event") as log:
            await self.updates.prepare(self.store, job)
        log.assert_called_once_with("upgrade.preview_failed", reason="OSError")
        self.assertEqual(self.store.get(JOB)["phase"], "failed")
        self.assertFalse(self.updates.handoff)

    def test_native_helper_measures_bytes_across_retries(self):
        job = dict(id="download", attempt="test", phase="checking", version="5.1.2")
        self.store.set(JOB, job)
        with patch.object(updater.time, "time", return_value=1000) as clock:
            upgrade.exchange(self.store, {})

            def transfer(root, version, attempt, pinned, progress):
                def state():
                    return upgrade.snapshot(self.store, self.updates)
                self.assertEqual(state()["download"]["elapsed"], 0)
                progress(100, 4000)
                clock.return_value += 2
                progress(2100, 4000)
                self.assertEqual(state()["download"]["bytes_per_second"], 1000)
                updater.network.observer.get()(dict(stage="program", reason="timeout", attempts=1))
                self.assertNotIn("received", state()["job"])
                clock.return_value += 2
                progress(2600, 4000)
                self.assertIsNone(state()["download"]["bytes_per_second"])
                self.assertNotIn("network", state()["job"])
                self.assertEqual(state()["download"]["elapsed"], 4)
                self.assertEqual(state()["job"]["total"], 4000)

            with patch.object(updater, "stage", transfer), patch.object(
                    updater.time, "monotonic", side_effect=lambda: clock.return_value):
                updater.worker(self.root, job["id"], job["version"], job["attempt"])
            self.assertNotIn("download", upgrade.snapshot(self.store, self.updates))

    async def test_stage_network_failure_survives_helper_exit_without_handoff(self):
        job = dict(id="transfer", version="5.1.1", phase="queued")
        self.store.set(JOB, job)
        def fail(*args):
            updater.network.retry("program", Mock(side_effect=TimeoutError))
        async def launch(_exe, _mode, root, job_id, version, attempt, **kwargs):
            with patch.object(updater, "stage", fail), patch.object(updater.time, "sleep"):
                with self.assertRaises(updater.network.UpdateError):
                    updater.worker(root, job_id, version, attempt)
            return Mock(returncode=1, wait=AsyncMock(return_value=1))
        with patch("asyncio.create_subprocess_exec", side_effect=launch):
            await self.updates.prepare(self.store, job)
        status = upgrade.snapshot(self.store, self.updates)["job"]
        self.assertEqual(status["phase"], "failed")
        self.assertEqual(status["network"], dict(stage="program", reason="timeout", attempts=3))
        self.assertFalse(self.updates.handoff)
        self.assertNotIn("network", self.store.get(JOB))

    async def test_preflight_and_ack_protect_switch(self):
        for busy, expired in ((True, False), (False, True), (False, False)):
            job = dict(id="test", version="5.0.0", phase="queued")
            self.store.set(JOB, job)
            def reply(store, update):
                if update.get("phase") == "switching":
                    store.set(ACK, dict(id="test", attempt=store.get(JOB)["attempt"], result="ready"))
                if expired and "commit" in update:
                    store.delete(ACK)
                return upgrade.exchange(store, update)
            async def launch(_exe, _mode, root, job_id, version, attempt, **kwargs):
                with patch.object(updater, "stage"):
                    updater.worker(root, job_id, version, attempt)
                return Mock(returncode=0, wait=AsyncMock(return_value=0))
            with patch("asyncio.create_subprocess_exec", side_effect=launch), \
                 patch.object(updater, "exchange", side_effect=reply), \
                 patch.object(updater, "pre_upgrade", side_effect=SystemExit(75) if busy else None), \
                 patch.object(self.updates, "shutdown") as stop:
                await self.updates.prepare(self.store, job)
                await updater.asyncio.sleep(0)
                self.assertEqual(stop.called, not busy and not expired)
                self.assertEqual(committed(self.store.get(JOB)), stop.called)

    def test_wrong_or_expired_attempt_cannot_stage(self):
        job = dict(id="test", attempt="a" * 32, version="5.0.0", phase="checking")
        self.store.set(JOB, job)
        upgrade.exchange(self.store, {})
        with patch.object(updater, "stage") as stage:
            for job_id, token in (("other", job["attempt"]), ("test", "b" * 32), ("test", job["attempt"])):
                if token == job["attempt"] and job_id == "test":
                    self.store.delete(upgrade.HEARTBEAT)
                with self.assertRaises(RuntimeError):
                    updater.worker(self.root, job_id, job["version"], token)
            stage.assert_not_called()
        self.assertEqual(self.store.get(JOB), job)

    def test_signature_platform_digest_and_reported_identity(self):
        if not Path("/usr/bin/openssl").exists():
            self.skipTest("openssl unavailable")
        folder = self.root / "updates"
        folder.mkdir()
        key = self.root / "test.key"
        def run(*args):
            subprocess.run(["/usr/bin/openssl", *args], capture_output=True, check=True)
        run("genrsa", "-out", key, "2048")
        run("rsa", "-in", key, "-pubout", "-out", self.key)
        raw = folder / "manifest.json"
        binary = folder / updater.BINARY
        binary.write_bytes(b"fixture")
        def sign(identity):
            raw.write_text(json.dumps(self.offer(identity=identity, sha256=updater.digest(binary))))
            run("dgst", "-sha256", "-sign", key, "-out", folder / "manifest.sig", raw)
        sign("another-platform")
        with self.assertRaises(ValueError):
            updater.manifest(folder)
        sign(updater.identity("5.0.0"))
        self.assertEqual(updater.verified_binary(folder, "5.0.0"), binary)
        with patch.object(subprocess, "check_output", return_value="wrong"), self.assertRaises(ValueError):
            updater.stage(self.root, "5.0.0", "b" * 32, "local-" + updater.digest(binary))
        binary.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            updater.verified_binary(folder, "5.0.0")
        raw.write_text(raw.read_text() + " ")
        with self.assertRaises(subprocess.CalledProcessError):
            updater.manifest(folder)

    def test_slow_probe_keeps_a_deadline_and_rechecks_offer(self):
        source = self.root / "updates"
        source.mkdir()
        for name in ("manifest.json", "manifest.sig", updater.BINARY):
            (source / name).write_bytes(b"fixture")
        info = self.offer(sha256=updater.digest(source / updater.BINARY), expires=1050)
        pinned = "local-" + info["sha256"]

        def probe(command, *, timeout, **kwargs):
            self.assertEqual(command[1:], ["--identity"])
            self.assertEqual(timeout, 60)
            if delay > timeout:
                raise subprocess.TimeoutExpired(command, timeout)
            clock.return_value += delay
            return updater.identity("5.0.0")

        for delay, failure in ((18, None), (51, ValueError), (75, updater.IdentityProbeTimeout)):
            attempt = f"{delay:032x}"
            with self.subTest(delay=delay), patch.object(updater, "manifest", return_value=info), \
                 patch.object(subprocess, "check_output", side_effect=probe), \
                 patch.object(updater.time, "time", return_value=1000) as clock:
                if failure:
                    with self.assertRaises(failure):
                        updater.stage(self.root, "5.0.0", attempt, pinned)
                else:
                    updater.stage(self.root, "5.0.0", attempt, pinned)
                self.assertEqual(updater.slot(self.root, attempt).exists(), failure is None)
                self.assertIsNone(self.store.get(updater.ACTIVE))

    async def test_probe_timeout_keeps_old_service_and_records_reason(self):
        job = dict(id="test", version="5.0.0", phase="queued")
        self.store.set(JOB, job)
        process = Mock(returncode=updater.IdentityProbeTimeout.exit_code)
        with patch("asyncio.create_subprocess_exec", return_value=process), \
             patch.object(updater, "pre_upgrade") as backup, \
             patch.object(updater, "log_event") as log:
            await self.updates.prepare(self.store, job, "local-" + "c" * 64)
        log.assert_called_once_with("upgrade.identity_timeout", level="ERROR", version="5.0.0",
                                    timeout_seconds=60)
        backup.assert_not_called()
        self.assertEqual(self.store.get(JOB)["phase"], "failed")
        self.assertFalse(self.updates.handoff)
        self.assertEqual(self.previous.read_bytes(), b"old")

    def test_both_sources_persist_all_files_before_backup(self):
        import os
        import stat

        # Capture the on-disk entries that would survive a loss of dirty
        # pages, including the first update when builds/ doesn't exist yet.
        version = "5.0.0"
        source = self.root / "updates"
        source.mkdir()
        payload = b"fixture"
        files = {"manifest.json": b"manifest", "manifest.sig": b"signature", updater.BINARY: payload}
        for name, content in files.items():
            (source / name).write_bytes(content)
        info = self.offer(sha256=updater.digest(source / updater.BINARY))
        real_sync = os.fsync
        for online in (False, True):
            attempt = ("b" if online else "a") * 32
            target = updater.slot(self.root, attempt)
            synced = {}

            def sync(fd):
                real_sync(fd)
                st = os.fstat(fd)
                synced[st.st_ino] = (st.st_mode, st.st_size)

            def fetch(name, out, size, progress=None):
                content = files[updater.BINARY if name.endswith(".bin") else name]
                out.write(content)
                return len(content)

            def report(*args, **kwargs):
                self.assertFalse(target.exists())
                return updater.identity(version)

            pinned = ("" if online else "local-") + info["sha256"]
            job = dict(self.job, phase="checking", attempt=attempt)
            del job["committed"]
            self.store.set(JOB, job)
            upgrade.exchange(self.store, {})
            with patch.object(updater, "manifest", return_value=info), \
                 patch.object(updater.native_feed, "fetch", side_effect=fetch), \
                 patch.object(subprocess, "check_output", side_effect=report), \
                 patch.object(os, "fsync", side_effect=sync):
                updater.worker(self.root, job["id"], version, attempt, pinned)
            self.assertEqual(self.store.get(JOB)["phase"], "backup")
            for name, content in files.items():
                st = (target / name).stat()
                self.assertEqual(synced[st.st_ino], (st.st_mode, len(content)))
                self.assertEqual((target / name).read_bytes(), content)
            self.assertTrue(os.access(target / updater.BINARY, os.X_OK))
            for directory in (target, target.parent, self.root):
                self.assertTrue(stat.S_ISDIR(synced[directory.stat().st_ino][0]))
            self.assertIsNone(self.store.get(updater.ACTIVE))

    def test_build_sync_errors_never_authorize_cutover(self):
        import os
        from errno import EIO

        source = self.root / "updates"
        source.mkdir()
        for name in ("manifest.json", "manifest.sig", updater.BINARY):
            (source / name).write_bytes(b"fixture")
        info = self.offer(sha256=updater.digest(source / updater.BINARY))
        previous = ["f" * 32, "5.0.0.dev1"]
        self.store.set(updater.ACTIVE, previous)
        real_sync = os.fsync
        # Each file, then the slot, builds/, and the installation root.
        for fail_at in range(6):
            attempt = f"{fail_at:032x}"
            job = dict(id="one", phase="checking", attempt=attempt, version="5.0.0")
            self.store.set(JOB, job)
            upgrade.exchange(self.store, {})
            remaining = fail_at

            def fail_one(fd):
                nonlocal remaining
                if remaining == 0:
                    raise OSError(EIO, "injected sync failure")
                remaining -= 1
                real_sync(fd)

            with self.subTest(fail_at=fail_at), \
                 patch.object(updater, "manifest", return_value=info), \
                 patch.object(updater, "accept_offer"), \
                 patch.object(subprocess, "check_output", return_value=updater.identity("5.0.0")), \
                 patch.object(os, "fsync", side_effect=fail_one), \
                 patch.object(updater, "log_event") as log, self.assertRaises(OSError):
                updater.worker(self.root, "one", "5.0.0", attempt, "local-" + info["sha256"])
            log.assert_called_once_with("upgrade.build_sync_failed", level="ERROR",
                                        version="5.0.0", error_type="OSError", errno=EIO)
            self.assertEqual(self.store.get(JOB)["phase"], "downloading")
            self.assertFalse(committed(self.store.get(JOB)))
            self.assertEqual(self.store.get(updater.ACTIVE), previous)
            self.assertEqual(self.previous.read_bytes(), b"old")

    def test_slot_commit_and_interruption(self):
        for activate, readiness, phase in ((True, [True], "done"), (False, [True], "rolled_back"),
                                           (True, [False, True], "rolled_back"),
                                           (True, [False, False], "needs_help")):
            self.store.delete(updater.ACTIVE)
            self.store.set(JOB, self.job)
            with patch.object(updater, "launch") as launch, patch.object(updater, "ready", side_effect=readiness), \
                 patch.object(updater, "verified_binary", return_value="candidate"):
                launch.return_value.poll.return_value = None
                updater.trial(self.root, self.store, self.job, self.previous, "5.0.0.dev1", activate)
                self.assertEqual(launch.call_args_list[0].args[0], "candidate" if activate else self.previous)
            self.assertEqual(self.store.get(JOB)["phase"], phase)
            self.assertEqual(bool(self.store.get(updater.ACTIVE)), phase == "done")
            self.assertEqual(committed(self.store.get(JOB)), phase == "needs_help")
            self.assertEqual(self.previous.read_bytes(), b"old")

    def test_final_write_failure_reaps_and_preserves_fence(self):
        import sqlite3
        for activate in (True, False):
            for fault in ("readonly", "database is locked", "disk full"):
                with self.subTest(activate=activate, fault=fault), \
                     patch.object(updater, "launch") as launch, patch.object(updater, "ready", return_value=True), \
                     patch.object(updater, "verified_binary", return_value="candidate"):
                    child = launch.return_value
                    child.poll.return_value = None
                    if fault == "readonly":
                        self.store._connection.execute("PRAGMA query_only=ON")
                    try:
                        with patch.object(updater, "finish", wraps=updater.finish) as finish:
                            if fault != "readonly":
                                finish.side_effect = sqlite3.OperationalError(fault)
                            with self.assertRaises(sqlite3.OperationalError):
                                updater.trial(self.root, self.store, self.job, self.previous, "5.0.0.dev1", activate)
                    finally:
                        self.store._connection.execute("PRAGMA query_only=OFF")
                    expected = 2 if activate else 1
                    self.assertEqual(child.terminate.call_count, expected)
                    self.assertEqual(child.wait.call_count, expected)
                    self.assertTrue(committed(self.store.get(JOB)))
                    self.assertIsNone(self.store.get(updater.ACTIVE))

    def test_lost_commit_reply_uses_durable_selection(self):
        finish = updater.finish
        def lost(*args):
            finish(*args)
            raise OSError("lost commit reply")
        for activate in (True, False):
            self.store.delete(updater.ACTIVE)
            self.store.set(JOB, self.job)
            with patch.object(updater, "launch") as launch, patch.object(updater, "ready", return_value=True), \
                 patch.object(updater, "verified_binary", return_value="candidate"), patch.object(updater, "finish", lost):
                child = launch.return_value
                child.poll.return_value = None
                self.assertIs(updater.trial(self.root, self.store, self.job, self.previous, "5.0.0.dev1", activate), child)
                child.terminate.assert_not_called()
                self.assertEqual(self.store.get(JOB)["phase"], "done" if activate else "rolled_back")

    def test_first_failure_reaps_before_rollback(self):
        original = updater.finish
        def once(store, job, phase):
            if phase == "done":
                raise OSError("interrupted")
            original(store, job, phase)
        with patch.object(updater, "launch") as launch, patch.object(updater, "ready", return_value=True), \
             patch.object(updater, "verified_binary", return_value="candidate"), patch.object(updater, "finish", once):
            child = launch.return_value
            child.poll.return_value = None
            child.wait.side_effect = [subprocess.TimeoutExpired("candidate", 10), 0]
            updater.trial(self.root, self.store, self.job, self.previous, "5.0.0.dev1", True)
            child.kill.assert_called_once()
            self.assertEqual(self.store.get(JOB)["phase"], "rolled_back")
            self.assertIsNone(self.store.get(updater.ACTIVE))
