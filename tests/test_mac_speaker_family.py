import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from bind_host_speaker import bind
from mac_speaker_family import Family, FamilyChange, valid_key


class SpeakerFamilyTests(unittest.TestCase):
    def test_retire_old_grants_preserving_device_key_and_volume(self):
        with tempfile.TemporaryDirectory() as directory:
            family = Family(Path(directory))
            public_key = bytes(range(32))
            key = base64.urlsafe_b64encode(public_key).decode().rstrip("=")
            preserved = "blob-keypair = " + "11" * 32 + "\nvolume = 37\n"
            family.native.write_text(preserved + "blob-rec_0 = " + "cd" * 32 + public_key.hex()
                                     + "\nblob-pairing_psk = abc\nblob-rec_order = 00\nlast-server = old\n")
            self.assertEqual(family.slots(), [key])
            family.restrict_native_state(forget=False)
            self.assertEqual(family.slots(), [key])
            self.assertNotIn("blob-pairing_psk", family.native.read_text())
            family.remember(key, base="https://home.example")
            self.assertEqual(Family(family.folder).key, key)
            family.restrict_native_state(forget=True)
            self.assertEqual(family.native.read_text(), preserved)
            self.assertEqual(family.slots(), [])

    def test_corrupt_anchor_is_not_treated_as_first_install(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "family.json").write_text(json.dumps({"server_id":"Music Assistant"}))
            with self.assertRaises(ValueError):
                Family(folder)
            self.assertFalse(valid_key("A" * 42 + "B"))

    def test_managed_binding_never_exports_reusable_token(self):
        cli = Mock(return_value="connected=1\ntrust=unpaired\nclient_id=client\nserver_id=server")
        rpc = Mock(side_effect=[{"player_id":"client"},
                                {"type":"form","entries":[{"key":"pairing_token"}],"flow_id":"f"}])
        with tempfile.TemporaryDirectory() as d, patch("bind_host_speaker.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "tokens cannot be exported"):
                bind(Path(d), "Mac", cli, rpc, check_peer=lambda status: None)
        self.assertTrue(all(call.args == ("status-kv",) for call in cli.call_args_list))
        self.assertEqual(rpc.call_count, 2)

    def test_peer_change_during_pairing_stops_before_sending_pin(self):
        a, b = "A" * 43, "B" * 42 + "A"
        def pin_peer(status):
            if status["server_id"] != a:
                raise FamilyChange(a, status["server_id"], "https://ma.example")
        def status(key):
            return f"connected=1\ntrust=unpaired\nclient_id=client\nserver_id={key}\npairing_code=123456"
        cli = Mock(side_effect=[status(a),status(b)])
        rpc = Mock(side_effect=[{"player_id":"client"},
                                {"type":"form","entries":[{"key":"pairing_pin"}],"flow_id":"f"}])
        with tempfile.TemporaryDirectory() as d, patch("bind_host_speaker.time.sleep"):
            with self.assertRaises(FamilyChange):
                bind(Path(d), "Mac", cli, rpc, check_peer=pin_peer)
            self.assertEqual(rpc.call_count, 2)
            self.assertFalse((Path(d)/"host-speaker.json").exists())
