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
    import compose_update_worker as compose_worker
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

    def test_container_defaults_keep_fast_startup_and_two_minute_steady_checks(self):
        for name in ("Dockerfile", "Dockerfile.nas"):
            with self.subTest(name=name):
                self.assertIn("HEALTHCHECK --interval=2m --timeout=5s --start-period=90s --retries=3 ",
                              (ROOT / name).read_text())
        for name in ("compose.yaml", "compose.ha.yaml", "compose.v2-dev.yaml",
                     "deploy/first-run/CuckooCue-NAS.compose.yaml", "tools/windows-wizard/compose.yaml"):
            with self.subTest(name=name):
                block = (ROOT / name).read_text().split("    healthcheck:\n", 1)[1]
                for field in ("interval: 2m", "timeout: 5s", "start_period: 90s", "retries: 3"):
                    self.assertIn("      " + field, block.splitlines())

    def test_launcher_wait_covers_first_probe_even_without_fast_startup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "compose.yaml").touch()
            (root / ".env").touch()
            with patch.dict(os.environ, EL_IMAGE=""):
                host = compose_worker.Worker(root)
            for version, seconds in (("1.43", 150), ("1.44", 90), ("1.46", 90), ("unknown", 150)):
                with self.subTest(version=version), patch.object(host, "compose") as compose, \
                        patch.object(compose_worker, "command", return_value=version):
                    host.replace_service()
                    args = compose.call_args.args
                    self.assertIn("--wait", args)
                    self.assertEqual(args[args.index("--wait-timeout") + 1], str(seconds))
                    self.assertGreater(compose.call_args.kwargs["timeout"], seconds)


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

    def test_legacy_probe_and_interval_update_once_and_match_the_installers(self):
        with patch.object(compose_worker, "command", return_value="1.46"):
            worker.refresh_healthcheck(self.root, "demo")
        updated = json.loads(self.file.read_bytes())
        test = updated["services"]["listening-service"]["healthcheck"]["test"]
        self.assertEqual(test[0], "CMD-SHELL")
        self.assertIn("exec python -IS " + worker.PROBE + " --wizard;", test[1])
        self.assertIn(worker.LEGACY_CHECK, test[1])
        self.check.update(test=test, interval="2m", start_period="90s")
        self.assertEqual(updated, self.model)
        for name in ("deploy/first-run/CuckooCue-NAS.compose.yaml", "tools/windows-wizard/compose.yaml"):
            self.assertIn(test[1], " ".join(line.strip() for line in (ROOT / name).read_text().splitlines()))
        with patch.object(worker, "atomic_write") as write, patch.object(compose_worker, "command") as docker:
            worker.refresh_healthcheck(self.root, "demo")
            write.assert_not_called()
            docker.assert_not_called()

    def test_existing_lightweight_probe_is_also_migrated(self):
        for interval in ("15s", "30s", None):
            with self.subTest(interval=interval), patch.object(compose_worker, "command", return_value="1.44"):
                self.check.update(test=worker.WIZARD_CHECK, interval=interval, start_period="30s")
                if interval is None:
                    del self.check["interval"]
                self.file.write_text(json.dumps(self.model))
                worker.refresh_healthcheck(self.root, "demo")
                saved = json.loads(self.file.read_bytes())["services"]["listening-service"]
                self.assertEqual(saved["healthcheck"], dict(self.check, interval="2m", start_period="90s"))

    def test_existing_launcher_keeps_short_interval_on_old_or_unknown_docker(self):
        for api in ("1.43", "invalid", OSError("offline")):
            with self.subTest(api=api), patch.object(compose_worker, "command", side_effect=[api]):
                self.file.write_text(json.dumps(self.model))
                worker.refresh_healthcheck(self.root, "demo")
                saved = json.loads(self.file.read_bytes())["services"]["listening-service"]
                self.assertEqual(saved["healthcheck"], dict(self.check, test=worker.WIZARD_CHECK))

    def test_custom_timing_is_preserved(self):
        self.check["test"] = worker.WIZARD_CHECK
        for settings in (dict(interval="45s"), dict(start_interval="10s"), dict(start_period="60s")):
            with patch.dict(self.check, settings), patch.object(worker, "atomic_write") as write:
                self.file.write_text(json.dumps(self.model))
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
        with patch.object(compose_worker, "command", return_value="1.46"), \
                patch.object(worker, "atomic_write", side_effect=OSError("private detail")), \
                self.assertLogs(level="WARNING") as logs:
            worker.refresh_healthcheck(self.root, "demo")
        self.assertNotIn("private detail", str(logs.output))
        self.assertEqual(self.file.read_bytes(), before)
