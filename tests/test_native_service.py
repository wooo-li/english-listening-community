import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import native_service as service
from native_entry import run_service
from test_installation_identity import provision


class ServiceTests(unittest.TestCase):
    def test_clean_exit_preserves_code_without_creating_or_appending_failure_log(self):
        for installed, code in ((True, 0), (False, None)):
            with self.subTest(installed=installed, code=code):
                root = Path(self.enterContext(tempfile.TemporaryDirectory()))
                log = root / "startup-failure.log"
                if not installed:
                    log.write_text("previous failure\n")
                with patch.object(service, "check_protected") as guard, \
                        patch.object(service, "run", side_effect=SystemExit(code)), self.assertRaises(SystemExit) as raised:
                    run_service(root, installed=installed)
                self.assertEqual(raised.exception.code, code)
                if installed:
                    guard.assert_called_once_with(Path(sys.executable))
                    self.assertFalse(log.exists())
                else:
                    self.assertEqual(log.read_text(), "previous failure\n")

    def test_failures_still_log_redacted_diagnostics_and_propagate(self):
        for error in (SystemExit(1), SystemExit("private detail"), RuntimeError("private detail")):
            with self.subTest(error=error):
                root = Path(self.enterContext(tempfile.TemporaryDirectory()))
                with patch.object(service, "run", side_effect=error), self.assertRaises(type(error)) as raised:
                    run_service(root, installed=False)
                self.assertIs(raised.exception, error)
                log = (root / "startup-failure.log").read_text()
                self.assertIn(type(error).__name__, log)
                self.assertNotIn("private detail", log)
                self.assertNotIn(str(root), log)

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
