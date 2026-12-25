"""Phase 1 contract tests. Local keys, disposable installation and no Docker daemon."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from cuckoocue import update_protocol as protocol
from cuckoocue.update_state import Health, Journal
from listening.cutover import transition
from tools import paired_release, release_gate_v5 as gate
import test_release_gate_v5 as fixtures


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class PairedUpdate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.key, cls.public = root / "test.key", root / "test.pub"
        subprocess.run(["openssl", "genrsa", "-out", cls.key, "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", cls.key, "-pubout", "-out", cls.public],
                       check=True, capture_output=True)
        cls.initial = cls.offer("5.1.0", 1)
        cls.next = cls.offer("5.1.1", 2, cls.initial)
        cls.newer = cls.offer("5.2.0", 3, cls.next)
        cls.withdrawal = cls.sign(dict(protocol.verified(cls.next, cls.public), serial=3, withdrawn=True),
                                  cls.next)

    @classmethod
    def sign(cls, record, previous):
        raw = protocol.encoded(record)
        return paired_release.sign(raw, sha(raw), cls.key, cls.public, previous=previous)

    @classmethod
    def offer(cls, version, serial, previous=None, **changes):
        record = dict(schema="cuckoocue.pair/1", channel="stable", version=version, issued=1000+serial,
                      withdrawn=False, min_launcher=1, serial=serial, rollback=True, data_format=1,
                      inventory=sha(version.encode()),
                      native={t: fixtures.record(t+version) for t in protocol.NATIVE},
                      docker=dict(server_index=sha(("index"+version).encode()),
                                  updater=fixtures.record("worker"+version)))
        return cls.sign({**record, **changes}, previous)

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "journal.sqlite3"
        self.journal = self.open()
        self.journal.initialize(self.initial)
        self.old = self.journal.recover()
        self.new = protocol.select(protocol.verified(self.next, self.public), self.old.target)
        self.job = dict(id="request", attempt="first", phase="switching", version=self.new.version)
        self.ack = dict(id="request", attempt="first", result="ready")

    def program(self, pair):
        binary = self.root / "updater.pyz"
        binary.write_bytes(("worker"+pair.version).encode())
        return dict(program=binary, image=f"ghcr.io/wooo-li/cuckoocue:{pair.version}@sha256:{pair.server}")

    def open(self):
        return Journal(self.path, self.public, "docker-amd64", "household")

    def prepare(self):
        self.journal.observe(self.next)
        self.journal.prepare(self.job, self.new, "snapshot")

    def trial(self):
        self.prepare()
        self.job = transition(self.job, dict(id="request", commit="first", version=self.new.version),
                              True, self.ack)
        self.assertEqual(self.journal.trial(self.job, **self.program(self.new)), self.new)

    def ready(self, pair):
        return Health(self.job["attempt"], "household", pair, True, True, True)

    def test_inventory_to_verified_six_targets(self):
        fixture = fixtures.Distribution()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        for target, report in fixture.doc["platforms"].items():
            receipt = report["receipt"]
            receipt["trust"] = sha(self.public.read_bytes())
            (self.root / (receipt["payload"]+".bin")).write_bytes(target.encode())
        worker = self.root / "updater.pyz"
        worker.write_bytes(b"portable test updater")
        # Model the next release without changing the repository's release plan.
        inventory = gate.encoded(fixture.doc).replace(gate.VERSION.encode(), b"5.1.0")
        self.enterContext(patch.object(gate, "VERSION", "5.1.0"))

        def build():
            return paired_release.build(inventory, self.root, worker, self.public,
                                        serial=1, issued=1000, rollback=True, data_format=1, min_launcher=1)
        raw = build()
        packet = paired_release.sign(raw, sha(raw), self.key, self.public)
        with patch("time.time", return_value=2**34):
            record = protocol.verified(packet, self.public)
        self.assertEqual(record["inventory"], sha(inventory))
        for target in gate.PLATFORMS:
            pair = protocol.select(record, target)
            self.assertEqual(pair.server, pair.updater)
            self.assertEqual(pair.server, sha(target.encode()))
        for arch in gate.LINUX.values():
            pair = protocol.select(record, "docker-"+arch)
            self.assertEqual("sha256:"+pair.server, fixture.doc["images"]["server"]["digest"])
            self.assertEqual(pair.updater, sha(worker.read_bytes()))
        with self.assertRaises(ValueError):
            protocol.select(record, "linux-unknown")
        worker.write_bytes(b"substitution after review")
        with self.assertRaises(ValueError):
            paired_release.sign(build(), sha(raw), self.key, self.public)
        next(self.root.glob("*.bin")).write_bytes(b"changed")
        with self.assertRaises(ValueError):
            build()

    def test_reject_corrupt_unknown_or_ambiguous_manifests(self):
        first = json.loads(self.initial)
        first["signature"] = json.loads(self.next)["signature"]
        with self.assertRaises((ValueError, subprocess.CalledProcessError)):
            protocol.verified(protocol.encoded(first), self.public)
        record = protocol.verified(self.initial, self.public)
        for change in [dict(version="3.0.1"), dict(version="5.0.1"), dict(version="5.1.0rc1"), dict(version="5.01.0"),
                       dict(serial=True), dict(issued=0), dict(rollback=1), dict(schema=True),
                       dict(channel="preview"), dict(url="untrusted"), dict(min_launcher=False),
                       dict(native={}), dict(docker={"server_index": "a"*64}),
                       dict(docker=dict(record["docker"], updater=dict(sha256="x"*64, size=1))),
                       dict(docker=dict(record["docker"], updater=dict(sha256="a"*64, size=True))),
                       dict(docker=dict(record["docker"], updater=record["native"]["darwin-arm64"]))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                protocol.validate({**record, **change})

    def test_manual_migration_or_new_launcher_never_enters_trial(self):
        for field in (dict(min_launcher=2), dict(rollback=False), dict(data_format=2)):
            with self.subTest(field=field):
                packet = self.offer("5.1.1", 2, self.initial, **field)
                journal = Journal(self.root / next(iter(field)), self.public, self.old.target, "household")
                journal.initialize(self.initial)
                journal.observe(packet)
                pair = protocol.select(protocol.verified(packet, self.public), self.old.target)
                with self.assertRaises(ValueError):
                    journal.prepare(self.job, pair, "snapshot")
                self.assertEqual(journal.recover(), self.old)

    def test_no_mixed_pair_or_stale_commit(self):
        self.journal.observe(self.next)
        for pair in (replace(self.new, updater=self.old.updater), replace(self.new, target="docker-arm64"),
                     replace(self.new, server=self.old.server), replace(self.new, manifest=self.old.manifest)):
            with self.assertRaises(ValueError):
                self.journal.prepare(self.job, pair, "snapshot")
        with self.assertRaises(ValueError):
            self.journal.prepare(self.job, self.new, None)
        self.prepare()
        with self.assertRaises(ValueError):
            self.open().prepare(dict(self.job, attempt="other"), self.new, "second")
        for change in (dict(), dict(committed="other"), dict(committed="first", id="other"),
                       dict(committed="first", version="5.1.2")):
            with self.assertRaises(ValueError):
                self.journal.trial({**self.job, **change}, **self.program(self.new))
        self.assertEqual(self.journal.recover(), self.old)

    def test_cold_start_before_commit_and_during_trial(self):
        self.prepare()
        restarted = self.open()
        self.assertEqual(restarted.recover(), self.old)
        self.assertEqual(restarted.result(self.ready(self.old)), "restored")
        self.assertEqual(restarted.finish()["phase"], "rolled_back")
        restarted.acknowledge(transition(self.job, restarted.finish(), False, None))
        self.job["attempt"] = self.ack["attempt"] = "second"
        self.job["committed"] = "second"
        restarted.prepare({k: v for k, v in self.job.items() if k != "committed"}, self.new, "snapshot")
        restarted.trial(self.job, **self.program(self.new))
        self.assertEqual(self.open().recover(), self.old)
        self.assertEqual(self.open().recover(), self.old)
        self.assertEqual(self.open().result(self.ready(self.old)), "restored")
        self.assertEqual(self.open().status()["backup"], "snapshot")

    def test_loss_of_ack_and_two_consecutive_upgrades(self):
        self.trial()
        self.assertEqual(self.journal.result(self.ready(self.new)), "accepted")
        finish = self.journal.finish()
        done = transition(self.job, finish, False, None)
        restarted = self.open()
        self.assertEqual(restarted.recover(), self.new)
        self.assertEqual(restarted.finish(), finish)
        self.assertEqual(transition(done, finish, False, None), done)
        with self.assertRaises(ValueError):
            restarted.acknowledge(dict(done, attempt="other"))
        restarted.acknowledge(done)
        self.assertIsNone(restarted.finish())
        self.assertEqual(restarted.status()["previous"], self.old)
        restarted.observe(self.newer)
        latest = protocol.select(protocol.verified(self.newer, self.public), self.old.target)
        self.job.update(id="second", attempt="second", version=latest.version)
        self.job.pop("committed")
        restarted.prepare(self.job, latest, "second-snapshot")
        restarted.trial(dict(self.job, committed="second"), **self.program(latest))
        restarted.result(self.ready(latest))
        self.assertEqual(self.open().recover(), latest)
        self.assertEqual(self.open().status()["previous"], self.new)

    def test_unhealthy_candidate_and_recovery_stop_the_loop(self):
        self.trial()
        with self.assertRaises(ValueError):
            self.journal.result(replace(self.ready(self.new), attempt="stale"))
        self.assertEqual(self.journal.result(replace(self.ready(self.new), updater_ready=False)), "rollback")
        self.assertEqual(self.open().recover(), self.old)
        self.assertEqual(self.open().result(replace(self.ready(self.old), server_ready=False)), "needs_help")
        self.assertIsNone(self.open().recover())
        self.assertIsNone(self.journal.finish())
        with self.assertRaises(ValueError):
            self.journal.prepare(dict(self.job, attempt="other"), self.new, "snapshot")

    def test_crash_before_probe_and_late_candidate_reply(self):
        self.trial()
        self.assertEqual(self.journal.failed("first", self.new), "rollback")
        with self.assertRaises(ValueError):
            self.journal.result(self.ready(self.new))
        self.assertEqual(self.journal.failed("first", self.old), "needs_help")
        self.assertIsNone(self.open().recover())

    def test_withdrawal_during_trial_blocks_acceptance_and_replay(self):
        self.trial()
        self.journal.observe(self.withdrawal)
        self.assertEqual(self.journal.result(self.ready(self.new)), "rollback")
        self.assertEqual(self.open().recover(), self.old)
        with self.assertRaises(ValueError):
            self.open().observe(self.next)
        with self.assertRaises(ValueError):
            self.open().observe(self.offer("5.1.1", 2, self.initial, inventory="b"*64))

    def test_recheck_program_and_image_before_trial_and_on_recovery(self):
        self.prepare()
        job = dict(self.job, committed="first")
        files = self.program(self.new)
        with self.assertRaises(ValueError):
            self.journal.trial(job, files["program"], image=files["image"].split("@")[0])
        for data in (b"truncated", b"worker5.1.0"):
            files["program"].write_bytes(data)
            with self.assertRaises(ValueError):
                self.journal.trial(job, **files)
        self.assertEqual(self.journal.recover(), self.old)
        with self.assertRaises(ValueError):
            self.journal.verify_active(**files)
        self.assertEqual(self.journal.verify_active(**self.program(self.old)), self.old)

    def test_sqlite_interrupted_acceptance_leaves_old_release_selected(self):
        self.trial()
        # Abort the single write which would persist both the new slot and the decision.
        db = sqlite3.connect(self.path)
        try:
            db.execute("CREATE TRIGGER fault BEFORE INSERT ON journal BEGIN SELECT RAISE(ABORT, 'full'); END")
            with self.assertRaises(sqlite3.IntegrityError):
                self.journal.result(self.ready(self.new))
            db.execute("DROP TRIGGER fault")
        finally:
            db.close()
        self.assertEqual(self.open().recover(), self.old)

    def test_native_recovery_requires_a_matching_instance_and_fenced_scheduler(self):
        for target in protocol.NATIVE:
            with self.subTest(target=target):
                journal = Journal(self.root/target, self.public, target, "home")
                journal.initialize(self.initial)
                journal.observe(self.next)
                binary = self.root / "server"
                binary.write_bytes((target+self.new.version).encode())
                pair = protocol.check_files(protocol.verified(self.next, self.public), target, binary)
                journal.prepare(self.job, pair, "snapshot")
                journal.trial(dict(self.job, committed="first"), binary)
                self.assertEqual(journal.result(self.ready(pair)), "rollback")
                self.assertEqual(journal.recover().version, self.old.version)
                self.assertEqual(journal.result(Health("first", "home", journal.recover(), True, True, False)),
                                 "needs_help")

    def test_missing_or_foreign_journal_cannot_be_reinitialized_on_boot(self):
        with self.assertRaises(sqlite3.OperationalError):
            Journal(self.root/"missing", self.public, self.old.target, "household").recover()
        with self.assertRaises(sqlite3.OperationalError):
            self.journal.initialize(self.next)
        with self.assertRaises(ValueError):
            Journal(self.path, self.public, "win32-AMD64", "household").recover()
        with self.assertRaises(ValueError):
            Journal(self.path, self.public, self.old.target, "neighbor").recover()
