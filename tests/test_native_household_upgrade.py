"""Replay real v3.0.12 data. Service managers and Docker exports are simulated."""
import asyncio
from contextlib import closing
import json
from pathlib import Path
import secrets
import shutil
import tempfile
import unittest
from unittest.mock import Mock, patch

from legacy_household import authenticate, DB, NOW, Store
from listening.password_reset import SESSION_PREFIX, RESET_KEY
from test_household_baseline import legacy_home, inventory
from test_native_volumes import fixture, move, ParkedVolumes, rehearse


class NativeHouseholdTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.old, self.new = self.root / "legacy", self.root / "native"
        self.old.mkdir()
        self.password = secrets.token_urlsafe(24)
        legacy_home(self.old, self.password)
        self.enterContext(patch.object(move, "datetime")).now.return_value = NOW
        with closing(Store(self.old / "data" / DB)) as db:
            self.plans = db.items("plan:")
            self.totals = db.listening_totals("2026-12-16", "2026-12-17")
        self.original = inventory(self.old / "data")

    def check_copy(self, port):
        cfg = move.read(self.new / "config.json")
        self.assertEqual(cfg["port"], port)
        self.assertEqual(cfg["public_url"], f"http://127.0.0.1:{port}")
        self.assertEqual(move.read(self.new / move.BINDING)["client_id"], "speaker")
        self.assertEqual((self.new / "audio/故事.mp3").read_bytes(), b"fixture")
        with closing(Store(self.new / DB)) as db:
            self.assertFalse(db.items(SESSION_PREFIX))
            self.assertFalse(db.get(RESET_KEY))
            self.assertEqual(asyncio.run(authenticate(db, self.password, base=cfg["public_url"])), 200)
            self.assertEqual(db.items("plan:"), self.plans)
            self.assertEqual(db.listening_totals("2026-12-16", "2026-12-17"), self.totals)

    def check_retired(self):
        self.assertFalse((self.new / "activation.json").exists())
        self.assertFalse((self.new / "config.json").exists())
        data = self.old / "data"
        files = inventory(data)
        # SQLite may create an empty WAL and shared-memory index on a read-only open.
        for suffix in ("-wal", "-shm"):
            path = Path(DB + suffix)
            if path in files and path not in self.original:
                if suffix == "-wal":
                    self.assertEqual((data / path).stat().st_size, 0)
                del files[path]
        self.assertEqual(files, self.original)
        self.assertEqual((self.old / "audio/故事.mp3").read_bytes(), b"fixture")
        with closing(Store(data / DB)) as db:
            self.assertEqual(db.items("plan:"), self.plans)
            self.assertEqual(db.listening_totals("2026-12-16", "2026-12-17"), self.totals)
            self.assertEqual(asyncio.run(authenticate(db, self.password)), 200)

    def test_mac(self):
        jobs = Mock()
        jobs.inspect.return_value = dict(restart="unless-stopped", id="fixture")
        move.migrate(self.old, self.new, backend=jobs)
        self.assertEqual(move.trial(self.old, self.new, backend=jobs)["phase"], "trial")
        self.assertEqual(move.trial(self.old, self.new, backend=jobs, authorize=True)["phase"], "active")
        self.check_copy(50123)
        move.rollback(self.old, self.new, backend=jobs)
        jobs.restore.assert_called_once_with(jobs.inspect.return_value)
        self.check_retired()

    def volume(self, platform, port):
        item = fixture(platform)
        def export(*args):
            if args[0] == "inspect":
                return json.dumps([item])
            if args[0] == "ps":
                return item["Id"]
            if args[0] == "cp":
                mount = args[1].split(":")[1]
                folder = {"/data/.": "data", "/media/english/.": "audio"}[mount]
                shutil.copytree(self.old / folder, args[2], dirs_exist_ok=True)
                return ""
            self.fail("Unexpected Docker action")
        source = ParkedVolumes(platform, item["Id"])
        with (patch.object(ParkedVolumes, "registry", return_value=self.root),
              patch.object(source, "docker", side_effect=export)):
            rehearse(source, self.new)
            self.assertEqual(rehearse(source, self.new, trial=True)["phase"], "trial")
            self.assertEqual(rehearse(source, self.new, authorize=True)["phase"], "active")
            self.check_copy(port)
            rehearse(source, self.new, rollback=True)
            self.check_retired()

    def test_windows(self):
        self.volume("windows", 49130)

    def test_linux(self):
        self.volume("linux", 19098)
