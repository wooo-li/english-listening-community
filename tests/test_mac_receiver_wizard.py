import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from mac_installer import Install, manual_base
from mac_receiver_wizard import ReceiverWizard


class ReceiverSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.rpc = Mock()
        self.wizard = ReceiverWizard(Install(Path(tmp.name)), self.rpc, Mock(return_value=[]), manual_base)
        self.handler = SimpleNamespace(reply=Mock(), tr=lambda zh, en: en,
            server=SimpleNamespace(origin="http://127.0.0.1:12345", prefix="/test"))

    def test_does_not_contact_a_discovered_remote_http_server(self):
        self.wizard.servers = [("server-a", ("Family", "http://family.example:8095"))]
        self.wizard.handle(self.handler, "/test/receiver-connect", {"server": ["0"]})
        self.rpc.assert_not_called()
        self.assertIn("requires", self.handler.reply.call_args.args[1])
        self.assertIsNone(self.wizard.callback)

    def test_discovered_identity_must_match_before_login(self):
        self.wizard.servers = [("a", ("Family", "https://family.example"))]
        self.rpc.return_value = {"server_id": "b", "server_version": "2"}
        self.wizard.handle(self.handler, "/test/receiver-connect", {"server": ["0"]})
        self.assertIsNone(self.wizard.callback)

    def test_fresh_authorization_uses_same_host_for_native_endpoint(self):
        self.rpc.return_value = {"server_id": "a", "server_version": "2"}
        self.wizard.handle(self.handler, "/test/receiver-connect", {"address": ["https://family.example"], "port": ["8929"]})
        self.assertIn("https://family.example/login?", self.handler.reply.call_args.kwargs["location"])
        with patch.object(self.wizard, "configure", side_effect=RuntimeError) as configure:
            self.wizard.pair("session", None)
            args, kwargs = configure.call_args
            self.assertEqual(args[2], "family.example:8929")
            self.assertTrue(kwargs["receiver_only"])
        self.rpc.assert_called_with("https://family.example/api", "session", "auth/logout")

    def test_receiver_role_rejects_server_install_actions(self):
        self.wizard.handle(self.handler, "/test/install-ma", {})
        self.handler.reply.assert_called_once_with(404)
