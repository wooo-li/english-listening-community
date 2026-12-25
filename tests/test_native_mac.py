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
    def test_server_finder_metadata(self):
        import plistlib
        from tools import build_native_mac as builder
        for version in ("5.0.0", "5.0.0rc1", "5.0.0.dev1"):
            with self.subTest(version=version), patch.object(builder, "mac_icon") as icon, patch.object(builder.subprocess, "run"):
                app = builder.build(self.root, version)
                info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
                self.assertEqual(info["CFBundleShortVersionString"], "5.0.0")
                self.assertEqual(info["CFBundleVersion"], "5.0.0")
                self.assertEqual(info["CFBundleName"], "CuckooCue Server")
                self.assertEqual(icon.call_args.args[1], app / "Contents/Resources" / info["CFBundleIconFile"])
        with self.assertRaises(ValueError):
            builder.bundle_versions("5.invalid")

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
                return reply.status, reply.read().decode() if reply.status in (200, 409) else ""
            finally:
                conn.close()

        self.enterContext(patch.object(mac.Setup, "detect", return_value=None))
        self.assertIn("Mac preview", send("")[1])
        self.assertNotIn("Check a migration copy", send("")[1])
        self.assertIn("Start a separate household", send("")[1])
        self.assertIn("创建独立家庭", send("", "zh-CN")[1])
        self.assertIn("打开已有家庭", send("", "zh-CN")[1])
        self.assertIn("Mac 原生预览版", send("", "zh-CN")[1])
        with patch.object(mac.host.native_feed, "CHANNEL", "stable"):
            self.assertNotIn("Find a speaker installer", send("")[1])
            self.assertIn("Set up Music Assistant first", send("")[1])
            self.assertNotIn("仅让这台电脑当音箱", send("", "zh-CN")[1])
            self.assertIn("请先安装 Music Assistant", send("", "zh-CN")[1])
            with patch.object(mac.Setup, "platform", "Linux"):
                self.assertIn("/zh/install/linux.html", send("", "zh-CN")[1])
                self.assertIn("/install/linux.html", send("")[1])
            with patch.object(mac.Setup, "platform", "Windows"):
                self.assertIn('/zh/install/"', send("", "zh-CN")[1])
                self.assertIn("Find a speaker installer", send("")[1])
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

        with patch.object(mac.Setup, "start", side_effect=mac.host.InstallationBusy):
            for language, explanation in (("zh-CN", "收听正在进行或即将开始"), ("en", "Listening is active")):
                code, page = send("", language)
                self.assertEqual(code, 409)
                self.assertIn(explanation, page)
                self.assertFalse(getattr(server, "finished", False))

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

    def test_original_app_reopens_upgraded_service_without_reinstall(self):
        from test_installation_identity import provision, Store
        layout = provision(self.root)
        installed = self.root / "CuckooCue Server"
        installed.write_bytes(b"installed")
        store = Store(layout.database)
        store.set("native:build", ["a"*32, "5.0.1"])
        store.close()
        self.health = dict(status="ok", instance=layout.instance, version="5.0.1")
        with patch.object(mac.sys, "frozen", True, create=True), patch.object(mac, "apply_agent") as agent:
            self.assertEqual(mac.start(self.root), "http://127.0.0.1:19098/")
            agent.assert_not_called()
        self.assertEqual(installed.read_bytes(), b"installed")

    def test_only_installed_bootstrap_restarts(self):
        from test_installation_identity import provision
        provision(self.root)
        with self.assertRaises(ValueError):
            mac.start(self.root)
        binary = self.root / "CuckooCue Server"
        binary.write_bytes(b"existing")
        with patch.object(mac, "verified", side_effect=[None, "local"]), patch.object(mac, "apply_agent") as agent:
            self.assertEqual(mac.start(self.root), "local")
            self.assertEqual(agent.call_args.args[1]["ProgramArguments"][0], str(binary))
        self.assertEqual(binary.read_bytes(), b"existing")

    def legacy_install(self):
        import native_update as update
        from test_installation_identity import provision
        provision(self.root)
        binary = self.root / "CuckooCue Server"
        binary.write_bytes(b"old")
        installer = self.root / "installer"
        installer.write_bytes(b"new")
        key = self.root / "public.pem"
        key.write_bytes(b"test public key")
        self.enterContext(patch.object(update, "KEY", key))
        self.enterContext(patch.object(update, "__version__", "5.1.0"))
        self.enterContext(patch.object(update.native_feed, "CHANNEL", "stable"))
        self.enterContext(patch.object(update.native_feed, "PAIRED", True))
        self.enterContext(patch.object(mac.sys, "executable", str(installer)))
        self.identity = self.enterContext(patch.object(mac.subprocess, "check_output",
                                                       return_value=update.identity("5.0.1")))
        self.stop = self.enterContext(patch.object(mac, "apply_agent"))
        self.launch = self.enterContext(patch.object(mac, "_launch", return_value="updated"))
        return binary

    def test_legacy_running_launcher_is_upgraded_before_redirect(self):
        binary = self.legacy_install()
        with patch.object(mac, "verified", return_value="old URL"):
            self.assertEqual(mac.start(self.root), "updated")
        self.stop.assert_called_once_with(mac.LABEL, None, unload_only=True)
        self.launch.assert_called_once_with(self.root, expected="5.1.0")
        self.assertEqual(binary.read_bytes(), b"new")
        snapshot, = self.root.glob("pre-upgrade-*")
        for filename in ("config.json", "listening.sqlite3", "settings.json"):
            self.assertTrue((snapshot / filename).is_file())

    def test_legacy_failed_launch_restores_previous_program(self):
        binary = self.legacy_install()
        self.launch.side_effect = [RuntimeError("unhealthy"), "restored"]
        with self.assertRaisesRegex(RuntimeError, "unhealthy"):
            mac.start(self.root)
        self.assertEqual(binary.read_bytes(), b"old")
        self.assertEqual(self.stop.call_count, 2)
        self.launch.assert_called_with(self.root)

    def test_legacy_busy_or_incompatible_never_stops_service(self):
        from listening.store import Store
        binary = self.legacy_install()
        db = Store(self.root / "listening.sqlite3")
        self.addCleanup(db.close)
        db.set("engine:active", "plan_3")
        with self.assertRaisesRegex(RuntimeError, "Playback"):
            mac.start(self.root)
        db.set("engine:active", None)
        db.set("upgrade:job", {"phase": "switching"})
        with self.assertRaises(ValueError):
            mac.start(self.root)
        self.identity.return_value = self.identity.return_value[:-4] + "xxxx"
        with self.assertRaisesRegex(ValueError, "Incompatible"):
            mac.start(self.root)
        self.assertEqual(binary.read_bytes(), b"old")
        self.stop.assert_not_called()

    def test_handoff_requires_matching_server_and_updater(self):
        from test_installation_identity import provision
        layout = provision(self.root)
        self.health = dict(status="ok", instance=layout.instance, version="5.1.0")
        self.assertIsNone(mac.verified(self.root, "5.1.0"))
        self.health["updater"] = "5.0.1"
        self.assertIsNone(mac.verified(self.root, "5.1.0"))
        self.health["updater"] = "5.1.0"
        self.assertTrue(mac.verified(self.root, "5.1.0"))

    def test_paired_install_is_never_replaced_by_dmg(self):
        binary = self.legacy_install()
        with patch.object(mac, "verified", return_value="running"):
            for name in ("paired.enabled", "paired.sqlite3"):
                (self.root / name).touch()
                self.assertEqual(mac.start(self.root), "running")
                (self.root / name).unlink()
        self.assertEqual(binary.read_bytes(), b"old")
        self.identity.assert_not_called()
        self.stop.assert_not_called()

    def test_control_endpoint_must_be_local(self):
        for url in (None, "http://example.org:80/", "http://127.0.0.1:99999/", "http://127.0.0.1:80/setup/"):
            with self.assertRaises(ValueError):
                mac.host.control_url(url, "a"*64, rpc=self.remote)
        self.remote.assert_not_called()
