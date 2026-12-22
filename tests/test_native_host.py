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

    def test_household_lookup_requires_home_address_and_configured_account(self):
        rpc = Mock(side_effect=[{"status": "ok", "version": "3.0.10"},
                                {"configured": True, "setup_available": False}])
        for address in ("https://example.org", "169.254.169.254", "10.0.0.2/other", "8.8.8.8"):
            with self.assertRaises(ValueError):
                host.existing_household(address, rpc)
        rpc.assert_not_called()
        self.assertEqual(host.existing_household("10.0.0.10", rpc), "http://10.0.0.10:19098/")
        self.assertTrue(all(len(call.args) == 1 for call in rpc.call_args_list))
        with self.assertRaises(ValueError):
            host.existing_household("127.0.0.1", Mock(side_effect=[
                {"status": "ok", "version": "5.0.0.dev1"}, {"configured": False}]))

    def test_auth_failure_leaves_no_active_config(self):
        rpc = Mock(side_effect=[[], OSError("offline"), None])
        with self.assertRaises(OSError):
            host.install(self.root, "http://127.0.0.1:8095", "session", False,
                         timezone="UTC", request=rpc)
        self.assertFalse((self.root / "config.json").exists())
        self.assertEqual(rpc.call_args.args[-1], "auth/logout")


    def test_resume_each_first_write_without_reissuing_credentials(self):
        from unittest.mock import patch
        for cut in (1, 2, 3):
            root = self.root / str(cut)
            root.mkdir()
            original = host.private_json
            count = 0
            def write(path, value):
                nonlocal count
                count += 1
                if count == cut:
                    raise OSError("full")
                original(path, value)
            rpc = Mock(side_effect=[[], "durable", None, None])
            with patch.object(host, "private_json", write), self.assertRaises(OSError):
                host.install(root, "http://127.0.0.1:8095", "session", False, timezone="UTC", request=rpc)
            if cut == 1:
                self.assertEqual(host.status(root)["error"], "missing_config")
                self.assertEqual(rpc.call_count, 4)
                continue
            self.assertEqual(host.status(root), {"error": "setup_pending"})
            host.recover_setup(root)
            host.recover_setup(root)
            self.assertFalse((root / "setup.pending").exists())
            self.assertEqual(json.loads((root / "config.json").read_text())["ma_token"], "durable")
            self.assertEqual(rpc.call_count, 3)

    def test_reopen_checks_identity_and_never_exports_wizard(self):
        import native_service as service
        from unittest.mock import patch
        layout = provision(self.root)
        url = "http://127.0.0.1:19098/"
        out = self.root / "public.json"
        with self.assertRaises(ValueError):
            service.publish_control(self.root, url + "private/", out)
        service.publish_control(self.root, url, out)
        self.assertEqual(json.loads(out.read_text()), dict(url=url, instance=layout.instance))
        with patch.object(host, "request", return_value=dict(status="ok", instance="foreign")):
            with self.assertRaises(ValueError):
                service.reopen(out)
        with patch.object(host, "request", return_value=dict(status="ok", instance=layout.instance)):
            self.assertEqual(service.reopen(out), url)
        layout.config.unlink()
        self.assertEqual(host.status(self.root), {"error": "missing_config"})
        with self.assertRaises(ValueError):
            host.install(self.root, "http://localhost", "session", False, timezone="UTC", request=Mock())
        self.assertTrue(layout.database.exists())


class AdmissionTests(unittest.TestCase):
    def test_stable_disallows_preview_transfer_even_with_permit(self):
        from native_entry import check_admission
        for flag in ("--handoff", "--inspect-migration", "--park-desktop", "--resume-desktop"):
            check_admission("preview", [flag])
            with self.assertRaises(ValueError):
                check_admission("stable", [flag])
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for mode in ("--serve", "--service", "--installed-service", "--run"):
            check_admission("stable", [mode, str(root)])
            for name in ("activation.json", "source.json", "retired-config.json", "settings.json"):
                marker = root / name
                marker.write_text(json.dumps(dict(handoff="earlier")))
                with self.assertRaises(ValueError):
                    check_admission("stable", [mode, str(root)])
                marker.unlink()

    def test_orphaned_transfer_never_creates_a_token(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "source.json").touch()
        request = Mock()
        with self.assertRaises(ValueError):
            host.install(root, "http://localhost", "temporary", False, timezone="UTC", request=request)
        self.assertFalse((root / "config.json").exists())
        self.assertFalse(any("auth/token/create" in call.args for call in request.call_args_list))
