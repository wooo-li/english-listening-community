"""Open a disposable v3.0.12 household with current code, without starting it."""
import asyncio
from contextlib import closing
import os
import hashlib
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

from legacy_household import authenticate, DB, Engine, FakeMA, NOW, PAST, Store
from listening.password_reset import ACCOUNT_KEY, SESSION_PREFIX, RESET_KEY

BASELINE = "28e188161e9dbe2d4f627ea82d8bc8249d957f73"
ROOT = Path(__file__).resolve().parents[1]


def legacy_home(root, password):
    if not (ROOT / ".git").exists() or subprocess.run(
            ["git", "cat-file", "-e", BASELINE], cwd=ROOT, capture_output=True).returncode:
        raise unittest.SkipTest("requires v3.0.12 history")
    with tempfile.TemporaryDirectory() as tmp:
        checkout = Path(tmp)
        path = checkout / "legacy.tar"
        subprocess.run(["git", "archive", "-o", path, BASELINE, "listening", "tests/test_engine.py"],
                       cwd=ROOT, check=True)
        with tarfile.open(path) as archive:
            archive.extractall(checkout, filter="data")
        shutil.copyfile(ROOT / "tests/legacy_household.py", checkout / "fixture.py")
        subprocess.run([sys.executable, "-I", "-c",
                        "import sys,runpy;sys.path[:0]=['.','tests'];runpy.run_path('fixture.py', run_name='__main__')",
                        root], cwd=checkout, input=password, text=True, timeout=40, check=True)


def inventory(root):
    return {p.relative_to(root): hashlib.sha256(p.read_bytes()).digest()
            for p in root.rglob("*") if p.is_file()}


class HouseholdBaseline(unittest.IsolatedAsyncioTestCase):
    async def test_real_legacy_login_and_listening_state_survive_two_reopens(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        old, new = root / "old", root / "new"
        old.mkdir()
        password = secrets.token_urlsafe(24)
        await asyncio.to_thread(legacy_home, old, password)
        original = inventory(old)
        if os.name == "posix":
            from cuckoocue.container_home import household
            with self.assertRaises(ValueError), household(old / "data", wizard=True):
                self.fail("The container must not initialize over legacy data")
        shutil.copytree(old, new)
        with closing(Store(new / "data" / DB)) as db:
            account = db.get(ACCOUNT_KEY)
            self.assertTrue(db.items(SESSION_PREFIX))
            self.assertTrue(db.get(RESET_KEY))
            plans = db.items("plan:")
            plan = plans["plan:plan_3"]
            self.assertEqual(plan["progress"]["position"], 7)
            self.assertEqual(plan["session"]["status"], "paused")
            self.assertEqual(plan["draft"]["name"], "Unfinished edit")
            self.assertEqual(plan["config"]["days"]["thu"]["start"], "17:00")
            self.assertEqual(plan["config"]["cover_illustration"], 13)
            self.assertEqual(plans["plan:" + PAST]["archived"]["reason"], "cancelled")
            raw_history = list(db._connection.execute("SELECT * FROM listening_history ORDER BY day,plan_id"))
        for _ in range(2):
            with closing(Store(new / "data" / DB)) as db:
                player = FakeMA()
                engine = Engine(db, player, "speaker", timezone=NOW.tzinfo.key, now=lambda: NOW, plan_management=True)
                self.assertEqual(await authenticate(db, password), 200)
                self.assertEqual(await authenticate(db, password + "x"), 401)
                self.assertEqual(db.get(ACCOUNT_KEY), account)
                self.assertEqual(db.items("plan:"), plans)
                self.assertEqual(engine.get_plan("plan_3")["progress"]["position"], 7)
                self.assertEqual(db.listening_totals("2026-12-16", "2026-12-17"),
                                 {"2026-12-16": (90, 8), "2026-12-17": (0, 7)})
                self.assertEqual(list(db._connection.execute(
                    "SELECT * FROM listening_history ORDER BY day,plan_id")), raw_history)
                self.assertFalse(player.calls)
        self.assertEqual(inventory(old), original)
