"""Snapshot invariants shared by native and container upgrade rehearsals."""
import asyncio
from contextlib import closing
from datetime import timedelta
import json
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch

from legacy_household import DB, NOW, Store, authenticate
from test_household_baseline import legacy_home
from listening import household_snapshot as snapshot
from listening.cutover import ACK, HEARTBEAT, JOB
from listening.password_reset import ACCOUNT_KEY, SESSION_PREFIX, RESET_KEY


class CopyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.old = root / "old"
        self.old.mkdir()
        self.data = self.old / "data"
        self.audio = self.old / "audio"
        self.dest = root / "dest"
        self.dest.mkdir()
        self.media = self.dest / "audio"

    def prepare(self, now=NOW):
        return snapshot.copy_household(self.data, self.audio, self.dest, self.media, now=now)

    async def test_release_copy_filters_grants_but_preserves_household(self):
        password = secrets.token_urlsafe(24)
        await asyncio.to_thread(legacy_home, self.old, password)
        with closing(Store(self.data / DB)) as source:
            # Keep the WAL open with committed rows that are not yet checkpointed.
            for key in (ACK, HEARTBEAT, "auth/session:old"):
                source.set(key, 123)
            source.set("import:fixture", {"files": ["故事.mp3"]})
            original = source.items()
            with self.assertRaisesRegex(ValueError, "scheduled"):
                self.prepare(NOW + timedelta(hours=4, minutes=56))
            fingerprint = self.prepare()
            self.assertEqual(source.items(), original)
            self.assertTrue(source.get(RESET_KEY))
            self.assertTrue(source.items(SESSION_PREFIX))
        self.assertEqual((self.media / "故事.mp3").read_bytes(), b"fixture")
        self.assertEqual(snapshot.read_binding(self.dest / snapshot.BINDING)["client_id"], "speaker")
        with closing(Store(self.dest / DB)) as db:
            self.assertEqual(db.items(), {k: v for k, v in original.items() if not snapshot.transient(k)})
            self.assertFalse(db.items(SESSION_PREFIX))
            for key in (ACK, HEARTBEAT, RESET_KEY, "auth/session:old"):
                self.assertIsNone(db.get(key))
            self.assertEqual(await authenticate(db, password), 200)
            snapshot.verify_pair(self.data, self.audio, self.dest, self.media, fingerprint)
            with db.write_transaction() as tx:
                tx.execute("UPDATE listening_history SET manual=manual+0.25")
        with self.assertRaisesRegex(ValueError, "reconciliation"):
            snapshot.verify_pair(self.data, self.audio, self.dest, self.media, fingerprint)

    def small_household(self):
        self.data.mkdir()
        self.audio.mkdir()
        with closing(Store(self.data / DB)) as db:
            db.set(ACCOUNT_KEY, {"id": "fixture"})

    def test_refuse_busy_or_incomplete_household(self):
        self.small_household()
        with closing(Store(self.data / DB)) as db:
            for key, value in ((JOB, {"phase": "needs_help"}), ("engine:active", {"plan_id": "plan_3"}),
                               ("native:instance", "existing")):
                db.set(key, value)
                with self.assertRaises(ValueError):
                    self.prepare()
                db.delete(key)
        self.assertFalse(list(self.dest.iterdir()))
        (self.data / snapshot.BINDING).write_text(json.dumps({"name": "Incomplete"}))
        with self.assertRaisesRegex(ValueError, "binding"):
            self.prepare()

    def test_never_overwrite_or_nest_in_source(self):
        self.small_household()
        (self.dest / DB).write_bytes(b"other")
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertEqual((self.dest / DB).read_bytes(), b"other")
        nested = self.audio / "unexpected"
        nested.mkdir()
        with self.assertRaisesRegex(ValueError, "overlaps"):
            snapshot.copy_household(self.data, self.audio, nested, nested / "media", now=NOW)

    def test_change_mid_backup_blocks_activation(self):
        self.small_household()
        def change(*args, **kwargs):
            self.media.mkdir()
            with closing(Store(self.data / DB)) as db:
                db.set("plan:changed", {"revision": 2})
        with patch.object(snapshot.shutil, "copytree", side_effect=change):
            with self.assertRaisesRegex(ValueError, "reconciliation"):
                self.prepare()
        self.assertFalse((self.dest / "config.json").exists())
