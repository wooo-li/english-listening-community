import os
from pathlib import Path
import tempfile
import unittest

from cuckoocue.native import ownership
from listening.windows_files import open_log, rotate


class NativeWindowsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "家庭"
        self.root.mkdir()

    def test_installer_icon_frames(self):
        import struct
        from tools.installer_icons import windows_icon
        path = self.root / "CuckooCue.ico"
        windows_icon(path)
        blob = path.read_bytes()
        self.assertEqual(struct.unpack_from("<HHH", blob), (0, 1, 3))
        for i, size in enumerate((16, 32, 192)):
            w, h, length, start = struct.unpack_from("<BB6xII", blob, 6 + i * 16)
            frame = blob[start:start + length]
            self.assertEqual(len(frame), length)
            self.assertEqual((w, h), (size, size))
            self.assertEqual(struct.unpack_from(">II", frame, 16), (size, size))

    def test_installation_in_unicode_directory_with_spaces(self):
        from test_installation_identity import provision
        from cuckoocue.installation import Installation
        home = self.root / "CuckooCue Preview #1"
        home.mkdir()
        first = provision(home)
        self.assertEqual(Installation.load(home).verify(), first)
        self.assertEqual(list(home.resolve().glob("*.sqlite3")), [first.database])

    def test_update_rename_preserves_an_existing_build(self):
        # Exercise the real write-through rename on the Windows runner.
        import sys
        from unittest.mock import patch
        tools = str(Path(__file__).resolve().parents[1] / "tools")
        with patch.object(sys, "path", [tools, *sys.path]):
            import native_update

        target = self.root / "Service data" / "builds" / ("1" * 32)
        pending = target.with_suffix(".pending")

        def publish(content):
            pending.mkdir(parents=True)
            for name in (native_update.BINARY, "manifest.json", "manifest.sig"):
                (pending / name).write_bytes(content)
            native_update._publish_build(pending, target)

        publish(b"original")
        self.assertFalse(pending.exists())
        with self.assertRaises(OSError):
            publish(b"replacement")
        for name in (native_update.BINARY, "manifest.json", "manifest.sig"):
            self.assertEqual((target / name).read_bytes(), b"original")

    def test_exclusion_and_restart(self):
        with ownership(self.root):
            with self.assertRaises(BlockingIOError), ownership(self.root):
                self.fail("second scheduler admitted")
        with ownership(self.root):
            pass

    def test_export_and_rotation_reject_links(self):
        with os.fdopen(open_log(self.root, "listening.jsonl", writing=True), "wb") as stream:
            stream.write(b"{}\n")
        rotate(self.root, 2)
        archived = self.root / "listening.jsonl.1"
        self.assertEqual(archived.read_bytes(), b"{}\n")
        os.link(archived, self.root / "extra")
        with self.assertRaises(OSError):
            open_log(self.root, archived.name)
        with self.assertRaises(OSError):
            rotate(self.root, 2)

    @unittest.skipUnless(os.name == "nt", "requires NTFS and Win32")
    def test_packaged_timezone(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        import native_service
        self.assertTrue(native_service.zone())


class ShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_attach_stop_watcher_after_app_creation(self):
        from aiohttp import web
        from listening.__main__ import service_shutdown, windows_application

        async def build():
            return web.Application()

        app = await windows_application(build())
        self.assertEqual(list(app.cleanup_ctx), [service_shutdown])
