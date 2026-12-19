import hashlib
import json
from pathlib import Path
import shutil
import subprocess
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
