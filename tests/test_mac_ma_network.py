import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import mac_ma_network as network


class ManagedNetworkTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manifest = self.root / "managed-ma.json"
        self.info = dict(address="192.0.2.10", api_port=48200, sendspin_port=48201,
                         stream_port=48202, autostart=True, server_id="home")
        self.manifest.write_text(json.dumps(self.info))
        (self.root / "data").mkdir()
        (self.root / "data/config.json").write_text(json.dumps(
            dict(ma_url="http://managed-ma:8095", ma_token="local-test")))
        self.address = self.mock("local_address", return_value="192.0.2.11")
        self.mock("local_json", return_value={"server_id": "home"})
        self.up = self.mock("subprocess.run")
        self.inspect = self.mock("subprocess.check_output", side_effect=lambda args, **kw:
            '{"Running":true}' if "inspect" in args else "127.0.0.1:48200")
        self.save = self.mock("update_streams")

    def mock(self, name, **kw):
        p = patch("mac_ma_network." + name, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def run_check(self):
        return network.reconcile(self.root, "docker", self.root / "compose.ma-mac.yaml")

    def test_unchanged_address_is_read_only(self):
        self.address.return_value = self.info["address"]
        self.run_check()
        self.inspect.assert_not_called()
        self.up.assert_not_called()
        self.save.assert_not_called()

    def test_change_updates_docker_and_streams_then_stops_writing(self):
        self.run_check()
        self.run_check()
        self.assertEqual(self.up.call_count, 1)
        env = self.up.call_args.kwargs["env"]
        self.assertEqual([env[k] for k in ("MA_LAN_IP","MA_API_PORT","MA_SENDSPIN_PORT","MA_STREAM_PORT")],
                         ["192.0.2.11","48200","48201","48202"])
        self.assertEqual(self.save.call_count, 1)
        self.assertEqual(json.loads(self.manifest.read_text()), dict(self.info,address="192.0.2.11"))

    def test_interrupted_save_retries_even_if_network_changes_back(self):
        self.save.side_effect = OSError()
        with self.assertRaises(OSError):
            self.run_check()
        self.assertTrue(json.loads(self.manifest.read_text())["network_update_pending"])
        self.address.return_value = self.info["address"]
        self.save.side_effect = None
        self.run_check()
        self.assertEqual(json.loads(self.manifest.read_text()), self.info)

    def test_leaves_stopped_service_stopped(self):
        self.inspect.side_effect = None
        self.inspect.return_value = '{"Running":false,"Error":""}'
        self.run_check()
        self.up.assert_not_called()
        self.assertEqual(json.loads(self.manifest.read_text()), self.info)

    def test_autostart_recovers_container_that_could_not_bind_old_address(self):
        self.inspect.side_effect = ['{"Running":false,"Error":"bind: cannot assign requested address"}',
                                    "127.0.0.1:48200"]
        self.run_check()
        self.up.assert_called_once()
        self.save.assert_called_once()

    def test_different_ma_never_receives_token(self):
        with patch.object(network,"local_json",return_value={"server_id":"other"}):
            with self.assertRaisesRegex(RuntimeError,"identity"):
                self.run_check()
        self.save.assert_not_called()
