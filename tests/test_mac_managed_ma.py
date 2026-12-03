"""Regression checks for the Mac wizard's empty-discovery branch."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import mac_managed_ma as managed


class ManagedMusicAssistantTests(unittest.TestCase):
    def test_new_loopback_ports_survive_reopening(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = Mock(root=root, pref=root / "settings.json")
            with patch.object(managed, "local_address", return_value="127.0.0.1"):
                info = managed.managed_settings(app, True)
            self.assertEqual(len({info["api_port"], info["sendspin_port"], info["stream_port"]}), 3)
            self.assertEqual(managed.managed_settings(app, False), info)
            env = managed.compose_env(info)
            self.assertEqual(env["MA_API_PORT"], str(info["api_port"]))
            self.assertEqual(env["MA_SENDSPIN_PORT"], str(info["sendspin_port"]))

    def test_legacy_manifest_pins_addresses_already_used_by_bound_receiver(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = Mock(root=root, pref=root / "settings.json")
            old = {"address": "192.0.2.1", "stream_port": 54000, "autostart": True}
            (root / "managed-ma.json").write_text(json.dumps(old))
            app.pref.write_text('{"ma_host_url":"http://127.0.0.1:54001"}')
            (root / "host-speaker").mkdir()
            (root / "host-speaker/family.json").write_text(
                '{"base":"http://127.0.0.1:54001","endpoint":"127.0.0.1:54002"}')
            with patch.object(managed.socket, "socket", side_effect=AssertionError("new port")):
                self.assertEqual(managed.managed_settings(app, True),
                                 dict(old, api_port=54001, sendspin_port=54002))

    def test_bounded_wait_without_a_speaker(self):
        rpc = Mock(return_value=[])
        with patch.object(managed.time, "monotonic", side_effect=[0, 1, 32]), patch.object(managed.time, "sleep"):
            managed.wait_for_renderers("http://localhost", "session", rpc)
        rpc.assert_called_once_with("http://localhost/api", "session", "players/all", {"return_unavailable": False})

    def test_wait_for_online_dlna_even_when_other_players_are_available(self):
        def player(domain, online=True):
            return {"player_id": domain, "available": True,
                    "output_protocols": [{"protocol_domain": domain, "available": online}]}
        rpc = Mock(side_effect=[[player("airplay")], [player("dlna", False)],
                                [player("dlna")], [player("dlna")]])
        with patch.object(managed.time, "monotonic", side_effect=range(20)), patch.object(managed.time, "sleep"):
            managed.wait_for_renderers("http://localhost", "session", rpc)
        self.assertEqual(rpc.call_count, 4)

    def test_installer_authorizes_only_managed_service_after_onboarding(self):
        app = Mock()
        with patch.object(managed, "local_json", side_effect=[{"token": "test"}, {"onboard_done": False}]):
            rpc = Mock(side_effect=[{}, {}, [], {"type": "form", "flow_id": "flow"},
                                       {"type": "finish", "result": {"instance_id": "files"}}])
            managed.connect(app, "http://localhost:8181", {"autostart": True, "stream_port": 54000,
                            "address": "192.0.2.1"}, "test-user", "test-password", rpc)
        self.assertTrue(all(call.args[0] == "http://localhost:8181/api" for call in rpc.call_args_list))
        self.assertEqual([call.args[2] for call in rpc.call_args_list], ["config/core/save", "config/onboard_complete",
                         "config/providers", "config/providers/setup", "config/flows/submit"])
        self.assertEqual(rpc.call_args.args[3]["values"], {"path": "/media/english", "content_type": "music"})
        app.authorize.assert_called_once_with("http://localhost:8181", "test", True, internal_url=managed.INTERNAL_URL,
                                              provider_id="files")

    def test_resume_reuses_matching_audio_library(self):
        rpc = Mock(side_effect=[
            [{"enabled": True, "instance_id": "files"}],
            {"flow_id": "inspect", "type": "form", "entries": [
                {"key": "path", "value": "/media/english"}, {"key": "content_type", "value": "music"}]},
            {},
        ])
        self.assertEqual(managed.ensure_audio_provider("http://localhost", "session", rpc), "files")
        self.assertEqual(rpc.call_args.args[2], "config/flows/abort")
