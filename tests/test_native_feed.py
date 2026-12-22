import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import native_feed as feed
from listening.upgrade import snapshot
from listening.cutover import JOB
from listening.store import Store


class FeedTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = b"preview"
        self.info = dict(channel="preview", deployment="native", bytes=len(self.data),
                         expires=4000000000, sha256=hashlib.sha256(self.data).hexdigest(),
                         min_launcher=1, version="5.0.1")

    def test_expiry_launcher_size_and_channel(self):
        for changes in [dict(expires=0), dict(bytes=True), dict(bytes=feed.LIMIT+1),
                        dict(channel="stable"), dict(deployment="compose"), dict(min_launcher=2)]:
            with self.assertRaises(ValueError):
                feed.check(dict(self.info, **changes))

    def test_discovery_does_not_download_payload(self):
        with patch.object(feed, "fetch") as fetch:
            self.assertEqual(feed.latest(lambda _: self.info), self.info)
        self.assertEqual([c.args[0] for c in fetch.call_args_list], ["manifest.json", "manifest.sig"])

    def test_offer_pinning_and_truncated_transfer(self):
        def transfer(name, out, limit, progress):
            out.write(self.data)
            return len(self.data)
        def get(pinned):
            feed.download(self.root, None, "server", "5.0.1", pinned, None)
        with patch.object(feed, "metadata", return_value=self.info), patch.object(feed, "fetch", transfer):
            with self.assertRaises(ValueError):
                get("0"*64)
            self.data = b"incomplete"
            with self.assertRaises(ValueError):
                get(self.info["sha256"])
            self.assertFalse((self.root / "server").exists())
            self.data = b"preview"
            get(self.info["sha256"])
            self.assertEqual((self.root / "server").read_bytes(), self.data)

    def test_progress_is_scoped_to_attempt(self):
        db = Store(self.root / "test.sqlite3")
        self.addCleanup(db.close)
        db.set(JOB, dict(id="one", attempt="b", phase="downloading"))
        class Channel:
            def available(self):
                return True
        for attempt in ("a", "b"):
            db.set("native:download", dict(id="one", attempt=attempt, received=1024, total=2048))
            self.assertEqual("received" in snapshot(db, Channel())["job"], attempt == "b")
        self.assertNotIn("received", db.get(JOB))
