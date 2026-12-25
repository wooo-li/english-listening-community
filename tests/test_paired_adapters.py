"""Run launcher state transitions with real signed fixtures, SQLite and child processes."""
from contextlib import closing
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from cuckoocue import paired_feed as feed, paired_launcher as launch, update_protocol as protocol
from cuckoocue.update_state import Journal
from listening.cutover import JOB
from listening.store import Store
from listening.upgrade import exchange, snapshot
from tools import build_paired_worker
import test_paired_update as fixtures

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import nas_paired
    import nas_paired_worker as worker


class LocalHost:
    def __init__(self, root, task):
        self.root = root
        self.db = Store(root / "family.sqlite3")
        self.db.set(JOB, task)
        self.db.set("plan:3", {"position": 9})
        self.started = []
        self.fail = set()

    def exchange(self, fields):
        return exchange(self.db, fields)

    def job(self):
        return self.db.get(JOB)

    def files(self, pair):
        result = dict(program=feed.program(self.root, pair))
        if pair.target in protocol.CONTAINERS:
            result.update(image=feed.image(pair))
        return result

    def start(self, pair, program):
        self.started.append(pair.version)
        if pair.version in self.fail:
            raise RuntimeError("Failed health probe")
        return Mock(**{"poll.return_value": None})

    def stop(self, process):
        process.terminate()

    def help(self, job_id):
        self.exchange(dict(id=job_id, phase="needs_help"))


class Adapters(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = fixtures.PairedUpdate
        fixture.setUpClass()
        cls.addClassCleanup(fixture.doClassCleanups)
        cls.public, cls.original, cls.next = fixture.public, fixture.initial, fixture.next

    def installation(self, target, *, committed=True):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        journal = Journal(root / "paired.sqlite3", self.public, target, "home")
        old, new = [protocol.verified(packet, self.public) for packet in (self.original, self.next)]
        program = root / "bootstrap"
        prefix = target if target in protocol.NATIVE else "worker"
        program.write_bytes((prefix + old["version"]).encode())
        ref = feed.image(protocol.select(old, target)) if target in protocol.CONTAINERS else None
        with patch.object(feed, "notice", return_value=(self.original, old)):
            feed.enroll(journal, old["version"], program, ref=ref)
        journal.observe(self.next)
        program.write_bytes((prefix + new["version"]).encode())
        feed.cache(root, new, target, source=program)
        job = dict(id="request", attempt="attempt", phase="switching", version=new["version"])
        journal.prepare(job, protocol.select(new, target), "verified-backup")
        if committed:
            job.update(committed="attempt")
        host = LocalHost(root, job)
        self.addCleanup(host.db.close)
        return journal, host

    def test_all_targets_and_offline_restart(self):
        for target in sorted(protocol.NATIVE | protocol.CONTAINERS):
            with self.subTest(target=target), patch.object(feed, "fetch", side_effect=AssertionError):
                journal, host = self.installation(target)
                launch.switch(journal, host, activate=True)
                self.assertEqual(host.job()["phase"], "done")
                launch.switch(journal, host)
                self.assertEqual(host.started, ["5.1.1", "5.1.1"])
                self.assertEqual(journal.status()["previous"].version, "5.1.0")
                self.assertEqual(host.db.get("plan:3"), {"position": 9})

    def test_interruption_and_staging_damage(self):
        for case in ("cold", "corrupt", "server", "uncommitted", "both"):
            with self.subTest(case=case):
                journal, host = self.installation("docker-arm64", committed=case!="uncommitted")
                if case == "cold":
                    journal.trial(host.job(), **host.files(journal.status()["candidate"]))
                if case == "corrupt":
                    host.files(journal.status()["candidate"])["program"].write_bytes(b"broken")
                if case == "uncommitted":
                    host.exchange(dict(id="request", phase="failed"))
                if case in ("server", "both"):
                    host.fail.add("5.1.1")
                if case == "both":
                    host.fail.add("5.1.0")
                    with self.assertRaises(RuntimeError):
                        launch.switch(journal, host, activate=True)
                    self.assertEqual(host.job()["phase"], "needs_help")
                    self.assertEqual(host.started, ["5.1.1", "5.1.0"])
                    continue
                launch.switch(journal, host, activate=case!="cold")
                self.assertEqual(host.started[-1], "5.1.0")
                if case != "server":
                    self.assertEqual(host.started, ["5.1.0"])
                self.assertEqual(host.job()["phase"], "failed" if case=="uncommitted" else "rolled_back")
                self.assertEqual(host.db.get("plan:3"), {"position": 9})

    def test_lost_finish_response_replays_without_reverting(self):
        journal, host = self.installation("linux-x86_64")
        def lose(fields):
            exchange(host.db, fields)
            raise ConnectionError
        with patch.object(host, "exchange", side_effect=lose), self.assertRaises(ConnectionError):
            launch.switch(journal, host, activate=True)
        self.assertEqual(journal.status()["phase"], "accepted")
        launch.switch(journal, host)
        self.assertEqual(host.started, ["5.1.1", "5.1.1"])
        self.assertEqual(journal.status()["phase"], "done")

    @unittest.skipUnless(os.name == "posix", "NAS launcher requires POSIX child pipes")
    def test_real_portable_worker_identity_and_handshake(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "worker.pyz"
            archive.write_bytes(build_paired_worker.build(ROOT, "5.1.0"))
            self.assertEqual(archive.read_bytes(), build_paired_worker.build(ROOT, "5.1.0"))
            cmd = [sys.executable, "-I", str(archive)]
            self.assertEqual(subprocess.check_output([*cmd, "--identity"], text=True).strip(), "5.1.0")
            (root / "compose.yaml").touch()
            (root / ".env").touch()
            fake = root / "docker"
            fake.write_text("#!/bin/sh\necho ghcr.io/wooo-li/cuckoocue:5.1.0\n")
            fake.chmod(0o700)
            with patch.dict(os.environ, PATH=str(root)+os.pathsep+os.environ["PATH"], CC_PROJECT="unit"):
                host = nas_paired.Host(root)
                child = host.spawn(archive, "5.1.0")
                host.stop(child)
                with self.assertRaises(RuntimeError):
                    host.spawn(archive, "5.1.1")

    def test_layer_reports_never_count_unpacking_or_guess_total(self):
        def line(layer, value, status="Downloading"):
            return json.dumps(dict(id=layer, progressDetail=dict(current=value), status=status)).encode()+b"\n"
        conn = Mock()
        stream = io.BytesIO(line("a", 100)+line("b", 30)+line("a", 50)+line("b", 500, "Extracting"))
        stream.status = 200
        conn.getresponse.side_effect = [Mock(status=200, **{"read.return_value": b'{"ApiVersion":"1.48"}'}), stream]
        measured = []
        with patch.object(worker, "Engine", return_value=conn):
            worker.pull_image(Mock(server="a"*64), lambda *args: measured.append(args))
        self.assertEqual(measured, [(100, None), (130, None)])

    def test_download_progress_fenced_by_id_version_phase_and_liveness(self):
        with tempfile.TemporaryDirectory() as temp, closing(Store(Path(temp)/"test.sqlite3")) as store:
            job = dict(id="job", version="5.1.1", phase="downloading")
            store.set(JOB, job)
            exchange(store, dict(updater="5.1.0"))
            progress = dict(component="server", received=37, total=None)
            report = dict(id="job", version="5.1.1", progress=progress)
            exchange(store, report)
            self.assertEqual(snapshot(store)["job"], dict(job, **progress))
            self.assertEqual(snapshot(store)["updater"], "5.1.0")
            for bad in (dict(id="other"), dict(version="5.1.2"), dict(progress=dict(progress, total=36)),
                        dict(progress=dict(progress, received=True)), dict(progress=dict(progress, component="bad"))):
                with self.assertRaises(ValueError):
                    exchange(store, {**report, **bad})
            store.set(JOB, dict(job, phase="backup"))
            with self.assertRaises(ValueError):
                exchange(store, report)
            self.assertNotIn("received", snapshot(store)["job"])

    def test_signed_withdrawal_before_first_download_survives_restart(self):
        with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
            import native_paired as native
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Journal(root / "test.sqlite3", self.public, "linux-x86_64", "home")
            def notice(packet):
                return packet, protocol.verified(packet, self.public)
            with (patch.object(native, "journal", return_value=ledger),
                  patch.object(native.native, "KEY", self.public),
                  patch.object(feed, "notice", side_effect=[notice(self.next),
                               notice(fixtures.PairedUpdate.withdrawal), notice(self.next), notice(self.next)])):
                native.latest(root)
                self.assertTrue(native.latest(root)["withdrawn"])
                with self.assertRaises(ValueError):
                    native.latest(root)
                self.assertFalse(ledger.path.exists())
                ledger.initialize(self.original)
                with self.assertRaises(ValueError):
                    native.latest(root)
                self.assertFalse((root / "paired-offer.json").exists())

    def test_worker_requires_matching_commit_and_verified_backup(self):
        for lost in (True, False):
            with self.subTest(lost=lost), tempfile.TemporaryDirectory() as tmp:
                ledger = Journal(Path(tmp) / "state", self.public, "docker-amd64", "home")
                ledger.initialize(self.original)
                ledger.observe(self.next)
                job = dict(id="req", version="5.1.1", phase="switching", attempt="n")
                reply = dict(job, _cutover=1, _ack=dict(id="req", attempt="n", result="ready"))
                agent = object.__new__(worker.PairedWorker)
                agent.job, agent.ledger = job, ledger
                agent.pair = protocol.select(protocol.verified(self.next, self.public), ledger.target)
                agent.exchange = Mock(return_value=reply)
                agent.snapshot = ""
                with self.assertRaises(ValueError):
                    agent.switch(job, b"")
                self.assertEqual(ledger.status()["phase"], "idle")
                agent.snapshot = "Upgrade backup: /data/verified"
                agent.exchange = Mock(side_effect=[reply, ConnectionError() if lost else dict(job, committed="n")])
                with self.assertRaises(SystemExit) as result:
                    agent.switch(job, b"")
                self.assertEqual(result.exception.code, 76 if lost else 75)
                self.assertEqual(ledger.status()["phase"], "prepared")
                self.assertEqual(ledger.recover().version, "5.1.0")
