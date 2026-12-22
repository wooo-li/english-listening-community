"""Guard the evidence used by the offline, installed candidate rehearsal."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from check_candidate_v5 import seed, verify
from listening.store import Store


class CandidateRecovery(unittest.TestCase):
    def test_lost_time_or_history_fails_even_if_login_still_works(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        db = root / "listening.sqlite3"
        Store(db).close()
        plan = seed(root)
        verify(root, plan)
        self.assertEqual(plan["progress"]["session_remaining"], 1793)
        self.assertEqual(plan["session"]["date"], plan["daily"]["date"])
        self.assertEqual(plan["daily"]["date"], plan["progress"]["session_date"])
        self.assertEqual(plan["config"]["days"]["thu"]["minutes"], 45)
        with closing(Store(db)) as store:
            changed = store.get("plan:plan_3")
            changed["progress"]["session_remaining"] = 0
            store.set("plan:plan_3", changed)
            with self.assertRaises(AssertionError):
                verify(root, plan)
            store.set("plan:plan_3", plan)
        with closing(sqlite3.connect(db)) as conn, conn:
            conn.execute("DELETE FROM listening_history")
        with self.assertRaises(AssertionError):
            verify(root, plan)
