import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import release_v5 as candidate
from tools import pack_native_preview as signer


class CandidateTests(unittest.TestCase):
    def test_only_public_key_material_enters_export(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "bad"
        path.write_text("private data")
        with self.assertRaises(ValueError):
            candidate.stage(folder / "out", path)
        self.assertFalse((folder / "out").exists())

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL required")
    def test_candidate_signature_matches_installed_key_and_channel(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        key, public = root / "fixture", root / "public"
        subprocess.run(["openssl", "genrsa", "-out", key, "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", key, "-pubout", "-out", public], check=True, capture_output=True)
        fingerprint = candidate.anchor(public)
        version = candidate.VERSION + "rc1"
        binary = root / "candidate"
        binary.write_bytes(b"fixture")
        identity = f"cuckoocue-candidate/linux/x86_64/1/{version}/{fingerprint}"
        original = subprocess.check_output
        for value in (identity.replace("candidate", "preview"), identity.replace(fingerprint, "a"*64), identity):
            def command(cmd, **kwargs):
                if cmd[0] == binary:
                    return value
                return original(cmd, **kwargs)
            with patch.object(subprocess, "check_output", command):
                if value != identity:
                    with self.assertRaises(ValueError):
                        signer.pack(binary, key, root / "feed", version, channel="candidate")
                else:
                    signer.pack(binary, key, root / "feed", version, channel="candidate")
        manifest = json.loads((root / "feed/manifest.json").read_bytes())
        self.assertEqual(manifest["channel"], "candidate")
        self.assertEqual(manifest["sha256"], hashlib.sha256(binary.read_bytes()).hexdigest())

    def test_windows_builder_uses_native_ci_shell_and_staged_public_key(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with (patch.object(candidate, "ROOT", root),
              patch.object(candidate, "verify_source"),
              patch.object(candidate.sys, "platform", "win32"),
              patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "pwsh")) as run,
              self.assertRaises(subprocess.CalledProcessError)):
            candidate.desktop(root / "out")
        args = run.call_args.args[0]
        self.assertEqual(args[0], "pwsh.exe")
        self.assertEqual(args[args.index("-Key") + 1], root / "distribution.pem")
        self.assertEqual(args[args.index("-Version") + 1], candidate.VERSION)
        self.assertTrue(run.call_args.kwargs["check"])

    def test_all_native_builds_appear_in_download_catalog(self):
        catalog = (candidate.ROOT / "tools/pages/downloads-v5.json").read_text()
        for name, asset in candidate.PLAN.items():
            if name != "version":
                self.assertIn(asset, catalog)

    @unittest.skipUnless(shutil.which("docker") and sys.platform in {"linux", "darwin"}, "requires Docker Compose")
    def test_resolve_checkout_and_staged_defaults_without_environment_overrides(self):
        from listening import __version__
        from tools.check_release_v5 import check_defaults
        import os
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, EL_IMAGE="ignored", EL_V2_IMAGE="ignored"):
            check_defaults(candidate.ROOT, __version__)
            tmp = Path(tmp)
            public = tmp / "public.pem"
            subprocess.run(["openssl", "genrsa", "-out", tmp / "test", "2048"], check=True, capture_output=True)
            subprocess.run(["openssl", "rsa", "-in", tmp / "test", "-pubout", "-out", public],
                           check=True, capture_output=True)
            export = tmp / "export"
            candidate.stage(export, public)
            check_defaults(export, candidate.VERSION)
            tools = export / "tools"
            self.assertTrue((tools / "installer_icons.py").is_file())
            self.assertIn("Icon=cuckoocue-server\n", (tools / "native-linux/open.desktop").read_text())
            self.assertIn("/apps/cuckoocue-server.png", (tools / "build_native_service.py").read_text())
            self.assertIn("org.cuckoocue.server", (tools / "build_native_mac.py").read_text())
            setup = (tools / "native-windows/Setup.iss").read_text()
            self.assertIn("SetupIconFile=CuckooCue.ico", setup)
            self.assertIn("AppName=CuckooCue Server\n", setup)
            for action in ("stop", "delete"):
                self.assertIn(f'Parameters: "{action} CuckooCueServer"; '
                              f'RunOnceId: "CuckooCue.{action}Service"; Check: NeedsServiceCleanup;', setup)
            self.assertIn("VersionInfoVersion={#FileVersion}", setup)
            web = export / "deploy/first-run" / candidate.WEB
            web.write_text(web.read_text().replace("updater-" + candidate.VERSION, "updater-3.0.9"))
            with self.assertRaisesRegex(ValueError, "NAS"):
                check_defaults(export, candidate.VERSION)

    def test_cache_probe_refuses_local_hosts_and_stale_container(self):
        from tools import check_release_v5 as checks
        import os
        with patch.dict(os.environ, RUNNER_ENVIRONMENT="self-hosted"), patch.object(checks, "run") as docker:
            with self.assertRaises(RuntimeError):
                checks.check_cached_selection(candidate.ROOT, "trial")
            docker.assert_not_called()
        with (patch.object(sys, "platform", "linux"),
              patch.dict(os.environ, GITHUB_ACTIONS="true", RUNNER_ENVIRONMENT="github-hosted", EL_IMAGE="wrong"),
              patch.object(checks, "run"),
              patch.object(subprocess, "check_output", side_effect=["3.0.13", "3.0.13"]) as probe,
              self.assertRaisesRegex(ValueError, "Cached image selection")):
            checks.check_cached_selection(candidate.ROOT, "trial")
        self.assertNotIn("EL_IMAGE", probe.call_args.kwargs["env"])
        self.assertIn("never", probe.call_args.args[0])
