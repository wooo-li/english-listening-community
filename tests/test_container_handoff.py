"""No Docker or real household. Exercise the offline cutover boundary."""
from contextlib import closing
from datetime import timedelta
import os
import shutil
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import Mock, patch

from cuckoocue.container_home import MARK, household
from legacy_household import DB, NOW, Store
from test_household_baseline import legacy_home
from tools import container_handoff as handoff


@unittest.skipUnless(os.name == "posix", "Linux container filesystem")
class ContainerHandoffTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.old, self.dest = root / "old", root / "new"
        self.old.mkdir()
        legacy_home(self.old, secrets.token_urlsafe(24))
        self.check = Mock(return_value="original")
        self.clock = self.enterContext(patch.object(handoff, "current", return_value=NOW))
        self.target = self.dest / "data"

    def prepare(self):
        handoff.prepare(self.old, self.dest, parked=self.check)

    def switch(self, rollback=False):
        handoff.switch(self.old, self.dest, parked=self.check, rollback=rollback)

    def test_unmarked_until_explicit_activation_and_reversible_retirement(self):
        self.prepare()
        with self.assertRaises(ValueError), household(self.target, wizard=True):
            self.fail()
        self.clock.return_value = NOW + timedelta(hours=4, minutes=58)
        with self.assertRaisesRegex(ValueError, "scheduled"):
            self.switch()
        self.assertFalse((self.target / MARK).exists())
        self.clock.return_value = NOW
        self.switch()
        self.switch()
        with household(self.target, wizard=True), closing(Store(self.target / DB)) as db:
            self.assertEqual(db.get("plan:plan_3")["progress"]["position"], 7)
            with self.assertRaises(BlockingIOError):
                self.switch(rollback=True)
        self.switch(rollback=True)
        self.switch(rollback=True)
        with self.assertRaises(ValueError), household(self.target):
            self.fail()
        with self.assertRaisesRegex(ValueError, "Retired"):
            self.switch()
        self.assertFalse((self.old / "data" / MARK).exists())

    def test_no_rollback_after_new_progress(self):
        self.prepare()
        self.switch()
        with closing(Store(self.target / DB)) as db:
            plan = db.get("plan:plan_3")
            plan["progress"]["position"] += 1
            db.set("plan:plan_3", plan)
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            self.switch(rollback=True)
        self.assertTrue((self.target / MARK).is_dir())
        with closing(Store(self.old / "data" / DB)) as db:
            self.assertEqual(db.get("plan:plan_3")["progress"]["position"], 7)

    def test_changed_supervisor_or_corrupt_copy_does_not_start(self):
        self.check.side_effect = ["original", "restarted"]
        with self.assertRaisesRegex(ValueError, "changed"):
            self.prepare()
        self.assertFalse(self.dest.exists())
        self.check.side_effect = None
        self.prepare()
        self.check.return_value = "other"
        with self.assertRaisesRegex(ValueError, "mismatch"):
            self.switch()
        self.check.return_value = "original"
        (self.dest / "audio/故事.mp3").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            self.switch()
        self.assertFalse((self.target / MARK).exists())

    def test_full_disk_or_existing_target_does_not_touch_source(self):
        with patch.object(handoff.shutil, "disk_usage", return_value=Mock(free=1)):
            with self.assertRaisesRegex(ValueError, "space"):
                self.prepare()
        self.assertFalse(self.dest.exists())
        self.dest.mkdir()
        with self.assertRaisesRegex(ValueError, "unused"):
            self.prepare()

    def test_interrupted_copy_leaves_no_admitted_destination(self):
        with patch.object(handoff.shutil, "copyfile", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.prepare()
        self.assertEqual(list(self.old.parent.iterdir()), [self.old])
        self.prepare()
        self.assertFalse((self.target / MARK).exists())
        duplicate = self.old.parent / "duplicate"
        shutil.copytree(self.old, duplicate)
        with self.assertRaisesRegex(ValueError, "mismatch"):
            handoff.switch(duplicate, self.dest, parked=self.check)
        self.switch(rollback=True)
        with self.assertRaisesRegex(ValueError, "Retired"):
            self.switch()

    def test_docker_internal_ma_is_not_assumed_to_survive(self):
        cfg = self.old / "data/config.json"
        cfg.write_text(cfg.read_text().replace("ma.example", "music-assistant"))
        with self.assertRaisesRegex(ValueError, "external"):
            self.prepare()
        self.assertFalse(self.dest.exists())
