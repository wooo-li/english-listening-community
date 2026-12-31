"""Docker health contract, including the first-run wizard and older server images."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from listening import healthcheck

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "tools"), *sys.path]):
    import nas_paired_worker as worker


class ProbeTests(unittest.TestCase):
    def test_control_port(self):
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "config.json"
        for config, port in [({}, 8098), ({"port": 19098}, 19098)]:
            path.write_text(json.dumps(config))
            self.assertEqual(healthcheck.configured_port(path), port)
        for config in [None, [], {"port": True}, {"port": "8098"}, {"port": 0}, {"port": 65536}]:
            path.write_text(json.dumps(config))
            with self.assertRaises(ValueError):
                healthcheck.configured_port(path)
        with patch.object(healthcheck, "configured_port", side_effect=FileNotFoundError), \
                patch.object(healthcheck, "probe", return_value=True) as probe:
            self.assertFalse(healthcheck.main([]))
            self.assertTrue(healthcheck.main(["--wizard"]))
            probe.assert_called_once_with(19098, wizard=True)

    def check(self, body, *, status=200, wizard=False, extra=0):
        requests = []
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            server.settimeout(3)
            release = threading.Event()

            def serve():
                with server.accept()[0] as peer:
                    peer.settimeout(2)
                    with peer.makefile("rb") as request:
                        requests.append(request.readline())
                        while request.readline() not in (b"", b"\r\n"):
                            pass
                    if body is None:
                        release.wait(2)
                    elif body:
                        header = f"HTTP/1.1 {status} Test\r\nContent-Length: {len(body) + extra}\r\n\r\n"
                        peer.sendall(header.encode() + body)

            responder = threading.Thread(target=serve)
            responder.start()
            try:
                result = healthcheck.probe(server.getsockname()[1], wizard=wizard,
                                           timeout=.1 if body is None else 2)
            finally:
                release.set()
                responder.join(4)
            self.assertEqual(requests, [b"GET /health HTTP/1.1\r\n"])
            return result

    def test_only_valid_local_status_is_healthy(self):
        with patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:1", "no_proxy": ""}):
            self.assertTrue(self.check(b'{"status":"ok","version":"5.2.0"}'))
        self.assertTrue(self.check(b'{"status":"ok"}', wizard=True))
        self.assertTrue(self.check(b'{"status":"setup"}', wizard=True))
        self.assertFalse(self.check(b'{"status":"setup"}'))
        for status in (302, 500, 503):
            self.assertFalse(self.check(b'{"status":"ok"}', status=status))
        for body in (b'{"status":"error"}', b'[]', b'broken', b'{"status":"ok"}' + b' '*8192):
            self.assertFalse(self.check(body, wizard=True))
        self.assertFalse(self.check(b'{"status":"ok"}', extra=1))

    def test_timeout_disconnect_and_refusal(self):
        self.assertFalse(self.check(None))
        self.assertFalse(self.check(b""))
        with socket.socket() as bound:
            bound.bind(("127.0.0.1", 0))
            self.assertFalse(healthcheck.probe(bound.getsockname()[1]))

    def test_image_entrypoint_runs_without_app_or_site_packages(self):
        check = subprocess.run([sys.executable, "-IS", healthcheck.__file__, "--invalid"],
                               capture_output=True, timeout=10)
        self.assertEqual((check.returncode, check.stdout, check.stderr), (1, b"", b""))
        for name in ("Dockerfile", "Dockerfile.nas"):
            self.assertIn(json.dumps(["python", "-IS", worker.PROBE]), (ROOT / name).read_text())


class ManagedProbeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root / "compose.yaml"
        self.check = dict(interval="15s", timeout="5s", retries=3,
                          test=["CMD", "python", "-c", worker.LEGACY_CHECK])
        self.service = dict(image="${EL_IMAGE:?}", healthcheck=self.check, environment={"TZ": "UTC"})
        self.model = dict(name="demo-v5-runtime", volumes={"data": {"name": "demo_v5_data"}},
                          services={"listening-service": self.service})
        self.file.write_text(json.dumps(self.model))

    def test_only_test_changes_once_and_matches_the_installers(self):
        worker.refresh_healthcheck(self.root, "demo")
        updated = json.loads(self.file.read_bytes())
        test = updated["services"]["listening-service"]["healthcheck"]["test"]
        self.assertEqual(test[0], "CMD-SHELL")
        self.assertIn("exec python -IS " + worker.PROBE + " --wizard;", test[1])
        self.assertIn(worker.LEGACY_CHECK, test[1])
        self.check["test"] = test
        self.assertEqual(updated, self.model)
        for name in ("deploy/first-run/CuckooCue-NAS.compose.yaml", "tools/windows-wizard/compose.yaml"):
            self.assertIn(test[1], " ".join(line.strip() for line in (ROOT / name).read_text().splitlines()))
        with patch.object(worker, "atomic_write") as write:
            worker.refresh_healthcheck(self.root, "demo")
            write.assert_not_called()

    def test_custom_or_foreign_models_are_untouched(self):
        with patch.object(worker, "atomic_write") as write:
            for obj, key, value in [(self.check, "test", ["CMD", "custom"]),
                                    (self.check, "disable", True), (self.service, "image", "other"),
                                    (self.service, "healthcheck", None),
                                    (self.model["volumes"]["data"], "name", "other"),
                                    (self.model, "name", "other")]:
                with patch.dict(obj, {key: value}):
                    self.file.write_text(json.dumps(self.model))
                    worker.refresh_healthcheck(self.root, "demo")
            write.assert_not_called()

    @unittest.skipIf(os.name == "nt", "NAS models use POSIX links")
    def test_does_not_follow_a_linked_model(self):
        real = self.file.rename(self.root / "other.yaml")
        self.file.symlink_to(real)
        worker.refresh_healthcheck(self.root, "demo")
        self.assertTrue(self.file.is_symlink())
        self.assertEqual(json.loads(real.read_bytes()), self.model)

    def test_write_failure_retains_the_old_check(self):
        before = self.file.read_bytes()
        with patch.object(worker, "atomic_write", side_effect=OSError("private detail")), \
                self.assertLogs(level="WARNING") as logs:
            worker.refresh_healthcheck(self.root, "demo")
        self.assertNotIn("private detail", str(logs.output))
        self.assertEqual(self.file.read_bytes(), before)
