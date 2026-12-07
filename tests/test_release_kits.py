import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from listening import __version__
from tools.build_release_kits import build, IMAGE


class ReleaseKitsTests(unittest.TestCase):
    def test_installers_pin_same_index_and_can_run_without_checkout(self):
        digest = "sha256:" + "a" * 64
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            build(root, digest)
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
                if role == "Mac":
                    subprocess.run([sys.executable, "tools/mac_installer.py", "--help"],
                                   cwd=kit, check=True, capture_output=True)
                else:
                    self.assertTrue((kit / "tools/upgrade-compose.sh").is_file())
