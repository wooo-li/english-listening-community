"""Native audio is part of one authenticated executable, including offline boot."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from cuckoocue.audio_engine import bundled, mp3
from cuckoocue.update_protocol import MAX_BINARY, NATIVE
from tools import native_audio, native_components


class NativeAudioTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.archive = self.root / bundled.ARCHIVE
        self.enterContext(patch.object(bundled, "_active", None))
        self.enterContext(patch.object(sys, "frozen", True, create=True))

    def write(self, names=bundled.TOOLS + bundled.DOCUMENTS):
        with ZipFile(self.archive, "w") as package:
            for name in names:
                package.writestr(name, name.encode())
        return dict(target=bundled.platform_id(), sha256=sha256(self.archive.read_bytes()).hexdigest())

    def versions(self, command, **kwargs):
        path = Path(command[0])
        self.assertTrue(path.is_absolute() and path.is_relative_to(self.root))
        self.assertEqual(path.read_bytes(), path.stem.encode())
        self.assertEqual(kwargs["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(command[1:], ["-version"])
        return Mock(stdout=f"{path.stem} version {bundled.VERSION} Copyright".encode())

    def test_offline_activation_uses_both_private_tools_and_real_probe_path(self):
        spec = self.write()
        with patch.dict(os.environ, PATH=""), patch.object(subprocess, "run", side_effect=self.versions) as run, \
                patch.object(mp3, "MP3") as decoder:
            decoder.return_value.decode.return_value = b"\\x01\\x00"
            info = bundled.activate(self.root, spec)
            self.assertEqual(info, dict(spec, version=bundled.VERSION, decoded=True))
            self.assertEqual(run.call_count, 2)
            decoder.return_value.decode.assert_called_once_with(44100, 4096)
            for tool in bundled.TOOLS:
                self.assertEqual(Path(mp3.audio_command(tool)).stem, tool)
                self.assertTrue(Path(mp3.audio_command(tool)).is_relative_to(self.root))
            with self.assertRaises(ValueError):
                bundled.command("other")

    def test_no_host_fallback_when_trial_is_unusable(self):
        for name in ("ffmpeg", "ffprobe"):
            with self.assertRaises(RuntimeError):
                bundled.command(name)
        with patch.object(sys, "frozen", False):
            self.assertEqual(bundled.command("ffprobe"), "ffprobe")
        with patch.object(subprocess, "run") as run:
            spec = self.write()
            for bad in [dict(spec, target="other"), dict(spec, sha256="0"*64)]:
                with self.assertRaises(ValueError):
                    bundled.activate(self.root, bad)
            for tools in [("ffmpeg",), ("ffmpeg", "../ffprobe")]:
                with self.assertRaisesRegex(ValueError, "contents"):
                    bundled.activate(self.root, self.write(tools + bundled.DOCUMENTS))
            run.assert_not_called()
            run.return_value.stdout = b"ffmpeg version 0"
            with self.assertRaisesRegex(ValueError, "version"):
                bundled.activate(self.root, self.write())
        self.assertFalse(bundled.available())

    def test_decode_failure_prevents_healthy_trial(self):
        with patch.object(subprocess, "run", side_effect=self.versions), patch.object(mp3, "MP3") as decoder:
            decoder.return_value.decode.return_value = bytes(4096)
            with self.assertRaisesRegex(ValueError, "Silent"):
                bundled.activate(self.root, self.write())
            self.assertFalse(bundled.available())

    def test_offline_license_export_is_exclusive(self):
        self.write()
        dest = self.root / "materials"
        bundled.export_source(self.root, dest)
        self.assertEqual({p.name for p in dest.iterdir()}, set(bundled.DOCUMENTS))
        with self.assertRaises(FileExistsError):
            bundled.export_source(self.root, dest)

    def test_offline_source_must_match_reviewed_digest_before_unpack(self):
        local = self.root / "wrong.tar.xz"
        local.write_bytes(b"unknown")
        with patch.dict(os.environ, CC_FFMPEG_SOURCE=str(local)), patch.object(native_audio, "compile_tools") as build:
            with self.assertRaisesRegex(ValueError, "digest"):
                native_audio.prepare(self.root, "linux-x86_64", "5.2.0rc1")
            build.assert_not_called()

    def test_new_packages_pin_audio_inside_server_only(self):
        with patch.object(native_components, "ROOT", self.root), patch.object(native_audio, "source") as source:
            self.assertEqual(native_components.configure(self.root, self.root, "5.1.3"), [])
            source.assert_not_called()
            source.return_value = self.root
            for target in NATIVE:
                with self.subTest(target=target), patch.object(bundled, "platform_id", return_value=target), \
                        patch.object(native_audio, "compile_tools") as build, \
                        patch.object(native_audio, "pack", return_value=self.archive):
                    self.write()
                    flags = native_components.configure(self.root, self.root, "5.2.0.dev1")
                    self.assertEqual(flags, ["--add-data", f"{self.archive}:."])
                    build.assert_called_once_with(self.root, target)
                    data = (self.root / "native_build.py").read_text()
                    self.assertIn("COMPONENTS = {}", data)
                    self.assertIn(sha256(self.archive.read_bytes()).hexdigest(), data)
                    self.assertIn(target, data)

    def test_builder_rejects_oversize_or_wrong_payload(self):
        binary = Mock()
        binary.stat.return_value.st_size = MAX_BINARY + 1
        with self.assertRaisesRegex(ValueError, "95 MiB"):
            native_components.check_binary(binary, "5.2.0")
        binary.stat.return_value.st_size = MAX_BINARY
        with patch.object(subprocess, "check_output", return_value=json.dumps(
                dict(decoded=True, version=bundled.VERSION, target="wrong"))):
            with self.assertRaisesRegex(ValueError, "not verified"):
                native_components.check_binary(binary, "5.2.0")


class NativeAudioIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_verified_native_service_never_uses_system_tools_or_legacy_setting(self):
        from aiohttp.test_utils import TestClient, TestServer
        from cuckoocue.native import deployment_for
        from listening.app import create_app
        from listening.config import Config

        for setting in (None, "0"):
            root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
            config = Config(ma_url="http://127.0.0.1:9", ma_token="unit-test", ha_url="",
                            public_url="http://127.0.0.1:8098", player_id="", provider_id="builtin",
                            audio_root=root / "audio", data_dir=root, auth_mode="local")
            config._deployment = deployment_for(root / "config.json")
            with (self.subTest(setting=setting), patch.dict(os.environ),
                  patch.object(bundled, "_active", bundled.Bundle(root, "a"*64, bundled.platform_id()))):
                os.environ.pop("CUCKOOCUE_AUDIO_ENGINE", None)
                if setting is not None:
                    os.environ["CUCKOOCUE_AUDIO_ENGINE"] = setting
                with patch("shutil.which", side_effect=AssertionError("native must not search PATH")):
                    app = await create_app(config, background=False)
                async with TestClient(TestServer(app)) as client:
                    health = await (await client.get("/health")).json()
                    self.assertEqual(health["audio_runtime"], bundled.VERSION)
                    self.assertTrue(health["audio_engine"])
                    self.assertIsNotNone(app["engine"].audio)
