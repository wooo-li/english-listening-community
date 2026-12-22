"""Exercise the real launcher with disposable data and no Docker."""
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest

from cuckoocue.native import deployment_for, ownership
from listening.config import Config
from listening.cutover import ACK
from listening.store import Store
from tools.pre_upgrade import pre_upgrade


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as sock:
        return sock.getsockname()[1]


@unittest.skipUnless(os.name == "posix", "Native Mac launcher")
class NativeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (self.root / "audio").mkdir()
        self.config = self.root / "config.json"
        self.port = free_port()
        self.values = dict(port=self.port, auth_mode="local", ma_url="http://127.0.0.1:1",
                           ma_token="test-only", provider_id="builtin",
                           public_url=f"http://127.0.0.1:{self.port}")
        self.config.write_text(json.dumps(self.values))

    def cli(self, path, *args):
        return [sys.executable, "-m", "listening", "--deployment", "native", "--config", str(path), *args]

    def test_defaults_and_read_only_validation(self):
        result = subprocess.run(self.cli(self.config, "--check"), capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["audio", "config.json"])
        cfg = Config.load(self.config, deployment=deployment_for(self.config))
        self.assertEqual((cfg.data_dir, cfg.audio_root), (self.root, self.root / "audio"))
        self.assertEqual(cfg.host, "127.0.0.1")
        self.assertEqual(cfg.announcement_origin("192.0.2.7"), cfg.public_url)
        legacy = Config.load(self.config, check_paths=False)
        self.assertEqual(legacy.data_dir, Path("/data"))
        self.assertEqual(legacy.announcement_origin("192.0.2.7"), f"http://192.0.2.7:{self.port}")
        Store(self.root / "listening.sqlite3").close()
        pre_upgrade(self.config, deployment=deployment_for(self.config), check_only=True)

    def test_conflict_before_store_including_alias_and_reset(self):
        alias = self.root / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        store = Store(self.root / "listening.sqlite3")
        self.addCleanup(store.close)
        store.set(ACK, {"attempt": "old"})
        store.set("local-auth/account", {"id": "private"})
        with ownership(self.root):
            result = subprocess.run(self.cli(alias / "config.json"), capture_output=True)
            self.assertIn(b"native.server_busy", result.stderr)
            self.assertEqual(store.get(ACK), {"attempt": "old"})
            result = subprocess.run(self.cli(self.config, "--reset-password"), capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(store.get("local-auth/password-reset")["account"], "private")
            with ownership(self.root / "other"):
                pass

    def test_port_conflict_does_not_initialize_database(self):
        with socket.create_server(("127.0.0.1", 0)) as other:
            self.values["port"] = other.getsockname()[1]
            self.config.write_text(json.dumps(self.values))
            result = subprocess.run(self.cli(self.config), capture_output=True, timeout=10)
            self.assertIn(b"native.start_failed", result.stderr)
            self.assertFalse((self.root / "listening.sqlite3").exists())

    def test_real_process_excludes_second_port_then_releases_after_kill(self):
        proc = subprocess.Popen(self.cli(self.config), env={**os.environ, "PATH": ""})
        try:
            deadline = time.monotonic() + 10
            while True:
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=1)
                try:
                    conn.request("GET", "/health")
                    if conn.getresponse().status == 200:
                        break
                except OSError:
                    pass
                finally:
                    conn.close()
                if proc.poll() is not None or time.monotonic() > deadline:
                    self.fail("native service failed to start")
                time.sleep(.05)
            other = self.root / "second.json"
            other.write_text(json.dumps(dict(self.values, port=free_port())))
            result = subprocess.run(self.cli(other), capture_output=True, timeout=10)
            self.assertIn(b"native.server_busy", result.stderr)
        finally:
            proc.kill()
            proc.wait(timeout=5)
        with ownership(self.root):
            pass
