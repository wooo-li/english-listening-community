"""Cross-platform host tests use loopback fixtures and an isolated household."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import native_host as host
from test_installation_identity import provision


class HostTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_zone_and_credential_lifetime(self):
        rpc = Mock(side_effect=[[], "durable", None])
        host.install(self.root, "http://127.0.0.1:8095", "session", False,
                     timezone="Asia/Singapore", request=rpc)
        cfg = json.loads((self.root / "config.json").read_text())
        self.assertEqual(cfg["timezone"], "Asia/Singapore")
        self.assertEqual(cfg["ma_token"], "durable")
        self.assertNotIn("session", str(cfg))
        self.assertEqual(rpc.call_args.args[-1], "auth/logout")
        self.assertEqual(cfg["host"], "127.0.0.1")

    def test_version_and_offline_repair_summary(self):
        layout = provision(self.root, "data")
        rpc = Mock(return_value=dict(instance=layout.instance, status="ok", version="5.0.1"))
        self.assertIsNone(host.verified(self.root, request=rpc, expected="5.0.0"))
        self.assertTrue(host.verified(self.root, request=rpc, expected="5.0.1"))
        info = host.status(self.root)
        self.assertEqual(info["instance"], layout.instance)
        self.assertNotIn("test-only", str(info))

    def test_auth_failure_leaves_no_active_config(self):
        rpc = Mock(side_effect=[[], OSError("offline"), None])
        with self.assertRaises(OSError):
            host.install(self.root, "http://127.0.0.1:8095", "session", False,
                         timezone="UTC", request=rpc)
        self.assertFalse((self.root / "config.json").exists())
        self.assertEqual(rpc.call_args.args[-1], "auth/logout")
