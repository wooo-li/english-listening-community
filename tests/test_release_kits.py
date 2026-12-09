import runpy
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from listening import __version__
from tools.build_release_kits import build, IMAGE


class ReleaseKitsTests(unittest.TestCase):
    def test_nas_kits_separate_permissions_and_pin_both_images(self):
        path = Path(__file__).resolve().parents[1] / "tools/linux-wizard/build.py"
        package = runpy.run_path(str(path))["build"]
        app = IMAGE + "@sha256:" + "a" * 64
        helper_digest = "sha256:" + "b" * 64
        with tempfile.TemporaryDirectory() as tmp, patch("subprocess.run"):
            root = Path(tmp)
            with self.assertRaises(ValueError):
                package(root, __version__, app)
            package(root, __version__, app, helper_digest)
            manual = (root / "CuckooCue-NAS.compose.yaml").read_text()
            web = (root / "CuckooCue-NAS-Web-Updates.compose.yaml").read_text()
            self.assertIn("image: " + app, manual)
            self.assertNotIn("docker.sock", manual)
            self.assertIn("CC_INITIAL_IMAGE: " + app, web)
            self.assertIn(f"image: ghcr.io/wooo-li/cuckoocue:updater-{__version__}@{helper_digest}", web)
            self.assertIn("target: /var/run/docker.sock", web)

    def test_installers_pin_same_index_and_can_run_without_checkout(self):
        digest = "sha256:" + "a" * 64
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            package = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tools/linux-wizard/build.py"))["build"]
            with patch("subprocess.run"):
                package(root, __version__, IMAGE + "@" + digest, "sha256:" + "b" * 64)
            web = root / "CuckooCue-NAS-Web-Updates.compose.yaml"
            build(root, digest, web)
            for role in ("Mac", "Compose"):
                name = f"CuckooCue-{role}-{__version__}"
                with ZipFile(root / (name + ".zip")) as archive:
                    archive.extractall(root)
                kit = root / name
                locked = IMAGE + "@" + digest
                self.assertEqual((kit / "release-image.txt").read_text().strip(), locked)
                compose = (kit / "compose.yaml").read_text()
                self.assertIn(locked, compose)
                self.assertNotIn("build:", compose)
                self.assertFalse((kit / ".env").exists())
                self.assertFalse((kit / "Dockerfile").exists())
                self.assertTrue((kit / "tools/compose_update_worker.py").is_file())
                if role == "Mac":
                    subprocess.run([sys.executable, "tools/mac_installer.py", "--help"],
                                   cwd=kit, check=True, capture_output=True)
                else:
                    self.assertTrue((kit / "tools/upgrade-compose.sh").is_file())
                    self.assertEqual((kit / "compose.web-updates.yaml").read_bytes(), web.read_bytes())
                    self.assertNotIn("docker.sock", compose)
