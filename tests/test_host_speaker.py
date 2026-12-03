import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from listening.host_speaker import queue_owner, read_binding
from listening.messages import host_speaker_name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from bind_host_speaker import bind, pairing_base


class HostSpeakerTests(unittest.TestCase):
    def test_pairing_credentials_require_https_except_on_loopback(self):
        self.assertEqual(pairing_base("http://localhost:8095"), "http://127.0.0.1:8095")
        for url in ("http://[::1]:8095", "http://127.0.0.1", "https://ma.example.org:9443"):
            self.assertEqual(pairing_base(url + "/"), url)
        for url in ("http://ma.example.org", "http://10.0.0.2", "http://0.0.0.0",
                    "http://localhost.example.org", "http://localhost@ma.example.org",
                    "http://host.docker.internal", "https://user@ma.example.org", "http://127.0.0.1/path"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                pairing_base(url)

    def test_named_browser_and_derived_routes_cannot_claim_host(self):
        route = {"protocol_domain": "sendspin", "output_protocol_id": "native-key"}
        parent = {"player_id": "ma-queue", "output_protocols": [route]}
        same_name = {"name": "Mac Studio", "player_id": "browser-key", "provider": "sendspin"}
        for rows in ([same_name], [dict(parent, output_protocols=[dict(route, derived_from="other")])],
                     [parent, dict(parent, player_id="other-queue")]):
            self.assertIsNone(queue_owner(rows, "native-key"))
        self.assertEqual(queue_owner([parent, same_name], "native-key"), "ma-queue")
        self.assertEqual(host_speaker_name("Mac Studio")["translations"]["zh-Hans"], "本机扬声器（Mac Studio）")

    def test_pin_after_new_flow_and_stable_native_queue(self):
        def status(trust, pin):
            return f"connected=1\nclient_id=native-key\ntrust={trust}\npairing_code={pin}"
        cli = Mock(side_effect=[status("unpaired", "000000"), status("unpaired", "123456"), status("paired", "")])
        queue = {"player_id": "native-key", "provider": "sendspin", "available": True}
        rpc = Mock(side_effect=[queue, {"type": "form", "flow_id": "f", "entries": [{"key": "pairing_pin"}]},
                                {"type": "finish"}, [queue], {"queue_id": "native-key", "available": True}])
        with tempfile.TemporaryDirectory() as root, patch("bind_host_speaker.time.sleep"):
            self.assertEqual(bind(Path(root), "Linux", cli, rpc), "native-key")
            binding = read_binding(Path(root)/"host-speaker.json")
            self.assertEqual(binding, {"name": "Linux", "client_id": "native-key", "player_id": "native-key"})
            self.assertEqual(rpc.call_args_list[2].args[1]["values"], {"pairing_pin": "123456"})

    def test_unconfigured_or_corrupt_binding(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "host-speaker.json"
            self.assertIsNone(read_binding(p))
            for value in ([], {"name": "Mac"}, {"name": "a\nb", "client_id": "a"}):
                p.write_text(json.dumps(value))
                self.assertIsNone(read_binding(p))
