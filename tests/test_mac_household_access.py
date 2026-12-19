"""The installer may offer a household QR only after successful account creation."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

if sys.platform == "win32":
    raise unittest.SkipTest("The Mac installer uses Unix file locking")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from mac_installer import Handler, Install, installer_image


class HouseholdAccessTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.install = Install(Path(directory.name))
        self.install.destination = "http://127.0.0.1:19098/"
        self.handler = object.__new__(Handler)
        self.handler.headers = {"Accept-Language": "en"}
        self.handler.server = SimpleNamespace(install=self.install, finished=False, opener="open",
                                              origin="http://127.0.0.1:8000", prefix="/private")
        self.handler.reply = Mock()
        self.handler.wifi_ready = Mock()

    @patch("mac_installer.subprocess.Popen")
    @patch("mac_installer.request")
    def test_waits_through_error_and_refresh_without_reopening(self, status, opener):
        status.side_effect = [subprocess.TimeoutExpired("curl", 1), {"configured": False},
                              {"configured": False}, {"configured": True}]
        for _ in range(3):
            self.handler.household_access()
            self.handler.wifi_ready.assert_not_called()
            self.assertFalse(self.handler.server.finished)
        opener.assert_called_once_with(["open", "http://127.0.0.1:8000/private/open-controls"])
        self.handler.household_access()
        self.handler.wifi_ready.assert_called_once()
        self.assertTrue(self.handler.server.finished)

    @patch("mac_installer.subprocess.Popen")
    @patch("mac_installer.request", return_value={"configured": True})
    def test_existing_household_goes_directly_to_sharing(self, status, opener):
        self.handler.household_access()
        opener.assert_not_called()
        self.handler.wifi_ready.assert_called_once()

    @patch("mac_installer.__version__", "3.0.6")
    def test_reopening_an_older_installer_keeps_the_newer_installed_image(self):
        pin = self.install.root / ".env"
        image = "ghcr.io/wooo-li/cuckoocue:3.0.7@sha256:" + "a" * 64
        pin.write_text("EL_IMAGE=" + image + "\n")
        self.assertEqual(installer_image(pin, "packaged"), (image, "3.0.7", False))
        pin.write_text("EL_IMAGE=" + image.replace("3.0.7", "3.0.5"))
        self.assertEqual(installer_image(pin, "packaged"), ("packaged", "3.0.6", True))
        pin.write_text("EL_IMAGE=unknown")
        with self.assertRaises(ValueError):
            installer_image(pin, "packaged")

    def test_source_installer_checks_the_application_version_even_with_a_cached_image(self):
        from listening import __version__
        self.install.data.mkdir()
        self.install.config.write_text('{"public_url":"http://127.0.0.1:19098","timezone":"UTC"}')
        self.install.pref.write_text('{"autostart":false}')
        with patch("mac_installer.FROZEN", False), patch("mac_installer.ROOT", self.install.root), \
                patch("mac_installer.subprocess.run", return_value=SimpleNamespace(returncode=0)) as docker, \
                patch("mac_installer.output", return_value="wrong-version") as version:
            self.install._start()
        self.assertEqual(self.install.status, "error")
        docker.assert_called_once()
        version.assert_called_once()
        ref = "ghcr.io/wooo-li/cuckoocue:" + __version__
        self.assertEqual(docker.call_args.args[0][-3:], ["image", "inspect", ref])
        self.assertEqual(version.call_args.args[0][-5:], [ref, "python", "-m", "listening", "--version"])
