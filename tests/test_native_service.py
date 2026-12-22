import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import native_service as service
from test_installation_identity import provision


class ServiceTests(unittest.TestCase):
    def test_setup_never_overwrites_missing_configuration(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        provision(root).config.unlink()
        with self.assertRaises(ValueError):
            service.run(root)

    def test_open_only_after_matching_health(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        provision(root)
        import time
        def supervise(path, serve):
            for _ in range(100):
                if (root / "open.url").is_file():
                    return
                time.sleep(.01)
            self.fail("missing endpoint")
        with patch.object(service.host, "verified", return_value="http://127.0.0.1:19098/"), \
                patch.object(service, "supervise", side_effect=supervise):
            service.run(root)
        self.assertEqual((root / "open.url").read_text(), "http://127.0.0.1:19098/")

    def test_writable_program_directory_is_not_a_service_installation(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with self.assertRaises(RuntimeError):
            service.check_protected(root / "launcher")
        self.assertEqual(list(root.iterdir()), [])

    def test_service_does_not_require_container_access(self):
        unit = Path(__file__).resolve().parents[1] / "tools/native-linux/cuckoocue-preview.service"
        text = unit.read_text()
        self.assertIn("User=cuckoocue-preview", text)
        self.assertIn("WantedBy=multi-user.target", text)
        self.assertNotIn("docker", text.lower())
