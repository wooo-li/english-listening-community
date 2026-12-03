import base64
import contextlib
import io
import json
import os
from pathlib import Path
import socket
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from build_receiver_installer import deb_member
from desktop_receiver import DesktopInstall, SetupError, asset_name, install_binary
from desktop_receiver_installer import Handler, WizardServer
from http.client import HTTPConnection
from threading import Thread
from receiver_process import player


class DesktopReceiverTests(unittest.TestCase):
    def test_debian_payload_does_not_emit_unsupported_pax_headers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            entry = root / "control"
            entry.write_text("Package: english-listening-receiver\n")
            os.utime(entry, ns=(1_800_000_000, 1_800_000_000))
            with tarfile.open(fileobj=io.BytesIO(deb_member(root))) as archive:
                self.assertEqual(archive.getmember("./control").pax_headers, {})

    def test_binary_must_match_embedded_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / asset_name("windows-x86_64")).write_bytes(b"not a verified release")
            with self.assertRaises(SetupError):
                install_binary(p, p, "windows-x86_64")
            self.assertFalse(any(p.glob("*.exe")))

    def test_private_player_never_listens_even_during_first_pair(self):
        with patch("receiver_process.subprocess.Popen") as spawn:
            with player(Path("."), Path("binary"), Path("empty"), "127.0.0.1:8927", "speaker", "pulse") as (_, opts):
                port = int(opts[-1])
                for family, address in [(socket.AF_INET, "0.0.0.0"), (socket.AF_INET6, "::")]:
                    if family == socket.AF_INET6 and not socket.has_ipv6:
                        continue
                    with socket.socket(family, socket.SOCK_STREAM) as sock:
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        with self.assertRaises(OSError):
                            sock.bind((address, port))
                self.assertNotIn("--allow-unpaired", spawn.call_args.args[0])
                self.assertNotIn("--input", spawn.call_args.args[0])

    def test_ready_requires_reconnecting_as_the_original_paired_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            native_key = bytes(range(32))
            key = base64.urlsafe_b64encode(native_key).decode().rstrip("=")
            (root / "receiver_process.py").write_text("# worker fixture")
            resources = root / "package"
            resources.mkdir()
            (resources / "receiver_process.py").write_text("# worker fixture")
            install = DesktopInstall(root, resources)
            running = {}

            @contextlib.contextmanager
            def start(profile, binary, config, endpoint, name, output):
                running.update(profile=profile, locked=config.name == "paired.conf")
                yield None, ["--port", "12345"]

            def bind_fixture(path, name, control, rpc, *, check_peer):
                paired = (path / "state").exists()
                check_peer({"server_id": key, "trust": "paired" if paired else "unpaired", "paired_servers": "1"})
                if not paired:
                    (path / "state").write_text("blob-rec_0 = " + ("ab" * 32) + native_key.hex())
                (path / "host-speaker.json").write_text(json.dumps(dict(client_id="id1", player_id="queue1", name=name)))
                return "queue1"

            def login(directory, interpreter, enable):
                self.assertTrue(enable)
                self.assertTrue(running["locked"])
                (directory / "running.json").write_text('["--port","54321"]')

            status = f"client_id=id1\nserver_id={key}\ntrust=paired\nconnected=1"
            with patch("desktop_receiver.install_binary", return_value=root / "cli"), patch(
                    "desktop_receiver.local_output", return_value="pulse"), patch("desktop_receiver.bind", bind_fixture), patch(
                    "desktop_receiver.player", start), patch("desktop_receiver.login_job", login), patch(
                    "desktop_receiver.subprocess.check_output", return_value=status) as cli:
                install.configure(install, "https://home.example", "home.example:8927", "ephemeral",
                                  Mock(), approved=None, receiver_only=True)
            self.assertEqual(cli.call_args.args[0][-1], "54321")
            self.assertEqual(json.loads((root / "host-speaker.json").read_text())["player_id"], "queue1")
            family = json.loads((running["profile"] / "family.json").read_text())
            self.assertEqual(family, dict(server_id=key, base="https://home.example", endpoint="home.example:8927"))

    def test_failed_pair_restores_original_autostart_and_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"speaker-original").mkdir()
            for name in ("state", "family.json", "paired.conf"):
                (root/"speaker-original"/name).write_text('{"server_id":"unknown"}' if name.endswith("json") else "old")
            spec = {"profile":"speaker-original"}
            (root/"active.json").write_text(json.dumps(spec))
            setup = DesktopInstall(root, root)
            with patch("desktop_receiver.install_binary", return_value=root/"cli"), patch("desktop_receiver.local_output", return_value="pulse"), patch("desktop_receiver.login_job") as job, patch("desktop_receiver.pair_family", side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    setup.configure(setup, "https://home.example", "home.example:8927", "session", Mock(), approved=None, receiver_only=True)
                self.assertEqual([args[0][-1] for args in job.call_args_list], [False, True])
            self.assertEqual(json.loads((root/"active.json").read_text()), spec)
            self.assertEqual((root/"speaker-original"/"state").read_text(), "old")
            self.assertEqual(list(root.glob("speaker-*")), [root/"speaker-original"])

    def test_wizard_requires_checkbox_and_same_origin_before_setup(self):
        with WizardServer(("127.0.0.1", 0), Handler) as s:
            s.origin, s.prefix = f"http://127.0.0.1:{s.server_port}", "/opaque"
            s.selected = False
            worker=Thread(target=s.serve_forever,daemon=True)
            worker.start()
            def post(origin, body):
                with contextlib.closing(HTTPConnection("127.0.0.1", s.server_port, timeout=3)) as c:
                    c.request("POST", "/opaque/role", body, {"Origin":origin})
                    return c.getresponse().status
            try:
                # Browsers may open an idle socket before sending the form on another.
                with socket.create_connection(s.server_address):
                    self.assertEqual(post("http://foreign.invalid","receiver=on"),403)
                    self.assertEqual(post(s.origin,""),403)
                    self.assertEqual(post(s.origin,"receiver=on"),303)
            finally:
                s.shutdown()
                worker.join()
