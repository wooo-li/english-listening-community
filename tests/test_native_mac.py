"""Exercise the preview wizard without calling Docker, launchctl or Bonjour."""
import hashlib
import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

if sys.platform == "win32":
    raise unittest.SkipTest("Mac launch agent")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import native_mac as mac


class MacNativeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.remote = self.enterContext(patch.object(mac, "request"))
        self.remote.side_effect = self.rpc
        self.health = {}
        self.calls = []

    def rpc(self, url, token=None, command=None, args=None):
        self.calls.append(command)
        if url.endswith("/info"):
            return {"server_id": "fixture", "server_version": "2.10.9"}
        if url.endswith("/health"):
            return self.health
        if command == "auth/token/create":
            return "test-long-lived"

    def test_bilingual_wizard_validates_origin_and_authorizes_once(self):
        self.enterContext(patch.object(mac, "discover_bonjour", return_value=[]))
        server = self.enterContext(mac.HTTPServer(("127.0.0.1", 0), mac.Setup))
        server.origin = f"http://127.0.0.1:{server.server_port}"
        server.prefix, server.root, server.pending = "/test", self.root, None
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)

        def send(path, lang="en", fields=None, origin=server.origin):
            conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                conn.request("POST" if fields else "GET", "/test/" + path,
                             urlencode(fields) if fields else None, {"Origin": origin, "Accept-Language": lang})
                reply = conn.getresponse()
                return reply.status, reply.read().decode() if reply.status == 200 else ""
            finally:
                conn.close()

        self.enterContext(patch.object(mac.Setup, "detect", return_value=None))
        self.assertIn("Mac preview", send("")[1])
        self.assertNotIn("Check a migration copy", send("")[1])
        self.assertIn("Start a separate household", send("")[1])
        self.assertIn("创建独立家庭", send("", "zh-CN")[1])
        self.assertIn("打开已有家庭", send("", "zh-CN")[1])
        self.assertIn("Mac 原生预览版", send("", "zh-CN")[1])
        fields = {"address": "127.0.0.1:8095", "docker_ma": "on"}
        self.assertEqual(send("connect", fields=fields, origin="http://example.org")[0], 403)
        for separate in ("", "off"):
            self.assertEqual(send("connect", fields=dict(fields, separate=separate))[0], 409)
            self.assertIsNone(server.pending)
        self.assertFalse((self.root / "config.json").exists())
        fields["separate"] = "on"
        self.assertEqual(send("connect", fields=fields)[0], 303)
        self.assertEqual(send("callback?code=test")[0], 303)
        self.assertEqual(send("callback?code=test")[0], 404)
        cfg = json.loads((self.root / "config.json").read_text())
        self.assertEqual(cfg["ma_url"], "http://127.0.0.1:8095")
        self.assertEqual(cfg["host"], "127.0.0.1")
        self.assertIn("host.docker.internal", cfg["announcement_base_url"])
        self.assertEqual(self.calls.count("auth/token/create"), 1)
        self.assertEqual(self.calls.count("auth/logout"), 1)

    def test_home_network_can_change_and_disconnect(self):
        from listening.local_auth import LocalAuth
        origin = "http://127.0.0.1:18000"
        for address in ("10.20.30.4", "10.20.30.5"):
            self.assertEqual(LocalAuth.household_origin(origin, address), f"http://{address}:18000")
        self.assertIsNone(LocalAuth.household_origin(origin, None))
        with self.assertRaises(ValueError):
            LocalAuth.household_origin(origin, "127.0.0.1")

    def test_unrelated_listener_is_not_reused(self):
        mac.install(self.root, "https://ma.example", "test", True)
        self.health = {"status": "ok", "instance": "not-ours"}
        self.assertIsNone(mac.verified(self.root))
        identity = json.loads((self.root / "settings.json").read_text())["identity"]
        self.health["instance"] = hashlib.sha256(identity.encode()).hexdigest()
        self.assertTrue(mac.verified(self.root).startswith("http://127.0.0.1:"))
        task = mac.agent(self.root)
        self.assertTrue(task["RunAtLoad"])
        self.assertEqual(task["ProgramArguments"][1:], ["--serve", str(self.root)])
        self.assertNotIn("docker", str(task).lower())
