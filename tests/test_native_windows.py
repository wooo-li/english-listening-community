import errno
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cuckoocue.native import ownership
from cuckoocue.audio_engine import bundled
from listening.windows_files import open_log, rotate

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "tools"), *sys.path]):
    import native_paired
    import native_service
    import native_update


class WindowsLauncherTests(unittest.TestCase):
    def test_uninstall_runs_each_service_action_once_after_reinstall(self):
        setup = Path(__file__).resolve().parents[1] / "tools/native-windows/Setup.iss"
        source = setup.read_text(encoding="utf-8")
        uninstall = source.split("[UninstallRun]", 1)[1]
        self.assertNotIn("UninstallLogMode=overwrite", source)
        for action in ("stop", "delete"):
            line, = (row for row in uninstall.splitlines() if f'Parameters: "{action} ' in row)
            self.assertIn(f'RunOnceId: "CuckooCue.{action}Service"', line)
            self.assertIn("Check: NeedsServiceCleanup", line)
        self.assertIn("ChangeFileExt(ExpandConstant('{uninstallexe}'), '.dat')", source)

    @unittest.skipUnless(sys.platform == "win32", "Requires Windows Inno Setup")
    def test_inno_reuses_legacy_cleanup_when_upgrading_and_reinstalling(self):
        """Exercise Inno log merging without registering a service or an application."""
        compiler = Path(os.environ.get("CC_ISCC") or
                        (Path(os.environ["ProgramFiles(x86)"]) / "Inno Setup 6/ISCC.exe"))
        if not compiler.is_file():
            self.skipTest("Inno Setup compiler not installed")
        setup = Path(__file__).resolve().parents[1] / "tools/native-windows/Setup.iss"
        source = setup.read_text(encoding="utf-8")
        check = source[source.index("function NeedsServiceCleanup"):source.index("function PrepareToInstall")]
        for legacy in (True, False):
            with self.subTest(legacy=legacy), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                app = root / "app"
                spec = root / "fixture.iss"
                # The marker models the service that Setup registers in ssPostInstall.
                header = f"""[Setup]
AppId=CuckooCue.Test.{root.name}
AppName=CuckooCue Test
AppVersion=1
DefaultDirName={app}
PrivilegesRequired=lowest
CreateUninstallRegKey=no
Uninstallable=yes
OutputDir=.
OutputBaseFilename=install
[Dirs]
Name: "{app}"
[Code]
function Installed: Boolean;
begin
  Result := FileExists(ExpandConstant('{{app}}\\service.marker'));
end;
{check}
[UninstallRun]
"""
                def run(program, *args):
                    subprocess.run([str(program), *args], cwd=root, check=True, timeout=90)

                silent = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
                for old in (legacy, False):
                    rows = []
                    for line in source.split("[UninstallRun]", 1)[1].strip().splitlines():
                        action = line.split('Parameters: "', 1)[1].split()[0]
                        options = " Flags: runhidden waituntilterminated" if old else line.split('CuckooCuePreview";', 1)[1]
                        rows.append(f'Filename: "{{cmd}}"; Parameters: "/D /C echo {action}>>calls"; '
                                    f'WorkingDir: "{root}";{options}')
                    spec.write_text(header + "\n".join(rows) + "\n", encoding="utf-8-sig")
                    run(compiler, "/Q", str(spec))
                    run(root / "install.exe", *silent)
                    (app / "service.marker").touch()
                run(root / "install.exe", *silent)
                uninstaller, = app.glob("unins*.exe")
                # Inno relaunches the uninstaller from a temporary copy. Wait
                # for the whole process tree before removing the fixture.
                run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                    "$ErrorActionPreference = 'Stop'; "
                    f"$p = Start-Process '.\\app\\{uninstaller.name}' "
                    "-ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' "
                    "-PassThru -Wait; exit $p.ExitCode")
                self.assertEqual((root / "calls").read_text().split(), ["stop", "delete"])

    def test_folder_denial_is_checked_once_before_testing_binary(self):
        denied = PermissionError(errno.EACCES, "denied")
        binary = Path("server.exe")
        with (
            patch.object(tempfile, "TMP_MAX", 3),  # Bound retries if the old probe returns.
            patch.object(Path, "open", side_effect=denied) as create,
            patch.object(os, "open", side_effect=denied) as open_binary,
        ):
            native_service.check_protected(binary)
            create.assert_called_once_with("xb")
            open_binary.assert_called_once_with(binary, os.O_WRONLY)

    def test_writable_program_still_fails(self):
        with (
            patch.object(Path, "open", side_effect=PermissionError(errno.EACCES, "denied")),
            patch.object(os, "open", return_value=42),
            patch.object(os, "close") as close,
        ):
            with self.assertRaisesRegex(RuntimeError, "Writable launcher"):
                native_service.check_protected(Path("server.exe"))
            close.assert_called_once_with(42)

    def test_probe_name_collision_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            probe = Path(folder) / ".cc-check-collision"
            probe.write_text("keep")
            with (
                patch.object(native_service.secrets, "token_hex", return_value="collision"),
                self.assertRaises(FileExistsError),
            ):
                native_service.check_protected(Path(folder) / "server.exe")
            self.assertEqual(probe.read_text(), "keep")

    def test_cleanup_error_does_not_make_directory_protected(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(Path, "unlink", side_effect=PermissionError(errno.EACCES, "denied")),
            self.assertRaises(PermissionError),
        ):
            native_service.check_protected(Path(folder) / "server.exe")

    def test_preview_executable_lock_is_bounded_and_fsync_required(self):
        path = Path(native_update.BINARY)
        denied = PermissionError(errno.EACCES, "busy")
        with (patch.object(os, "name", "nt"), patch.object(native_update.time, "sleep") as wait,
              patch.object(Path, "open") as open_file, patch.object(os, "fsync") as sync):
            stream = open_file.return_value
            open_file.side_effect = [denied, stream]
            native_update._sync_build_file(path)
            wait.assert_called_once()
            sync.assert_called_once_with(stream.fileno())
            open_file.side_effect = denied
            with self.assertRaises(PermissionError):
                native_update._sync_build_file(path)
            self.assertEqual(wait.call_count, 7)
            sync.assert_called_once()
            open_file.side_effect = None
            sync.side_effect = denied
            with self.assertRaises(PermissionError):
                native_update._sync_build_file(path)
            self.assertEqual(wait.call_count, 7)

    def test_runtime_and_payload_agree(self):
        for system, cpu, arch, target in [
            ("win32", "ARM64", "win-amd64", "AMD64"),
            ("win32", "AMD64", "win-amd64", "AMD64"),
            ("win32", "ARM64", "win-arm64", "ARM64"),
            ("linux", "aarch64", "linux-aarch64", "aarch64"),
            ("darwin", "arm64", "macosx", "arm64"),
        ]:
            with (
                self.subTest(system=system, cpu=cpu, arch=arch),
                patch("sysconfig.get_platform", return_value=arch),
                patch.object(sys, "platform", system),
                patch.object(native_update.platform, "machine", return_value=cpu),
                patch.object(native_update, "digest", return_value="test"),
                patch.object(native_paired, "Installation"),
            ):
                self.assertEqual(bundled.platform_id(), f"{system}-{target}")
                self.assertIn(f"/{system}/{target}/", native_update.identity("5.1.0"))
                self.assertEqual(native_paired.journal(Path("test")).target, f"{system}-{target}")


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
        self.assertTrue(native_service.zone())


class ShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_attach_stop_watcher_after_app_creation(self):
        from aiohttp import web
        from listening.__main__ import service_shutdown, windows_application

        async def build():
            return web.Application()

        app = await windows_application(build())
        self.assertEqual(list(app.cleanup_ctx), [service_shutdown])
