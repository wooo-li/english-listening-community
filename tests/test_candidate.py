"""The RC channel is isolated from both automatic migration and stable updates."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from listening.releases import compare_release
from tools import release_v5 as dist, pack_native_preview
sys.path.insert(0, str(dist.ROOT / "tools"))
import native_feed
from native_entry import check_admission
from native_update import version_order


class Candidate(unittest.TestCase):
    def test_candidate_order_and_channel(self):
        versions = ["5.0.0.dev2", "5.0.0rc1", "5.0.0rc2", "5.0.0rc10", "5.0.0"]
        self.assertEqual(sorted(reversed(versions), key=version_order), versions)
        self.assertEqual(compare_release(versions[1], versions[3]), "new")
        self.assertEqual(compare_release(versions[1], versions[1]), "current")
        self.assertEqual(compare_release(versions[3], versions[2]), "ahead")
        self.assertEqual(compare_release(versions[4], versions[2]), "unknown")
        with self.assertRaises(ValueError):
            check_admission("candidate", ["--handoff"])
        with patch.object(native_feed, "CHANNEL", "candidate"), self.assertRaises(ValueError):
            native_feed.fetch("manifest.json", None, 100)

    def test_numeric_rc_required(self):
        for n in (0, -1, 10000, True, "1"):
            with self.assertRaises(ValueError):
                dist.stage(None, None, rc=n)

    @unittest.skipUnless((dist.ROOT / ".git").exists(), "requires checkout")
    def test_private_export(self):
        with tempfile.TemporaryDirectory() as temp:
            tmp = Path(temp)
            public = tmp / "test.pem"
            src = tmp / "export"
            subprocess.run(["openssl", "genrsa", "-out", tmp / "fixture", "2048"], check=True, capture_output=True)
            subprocess.run(["openssl", "rsa", "-in", tmp / "fixture", "-pubout", "-out", public], check=True)
            dist.stage(src, public, rc=1)
            info = json.loads((src / "candidate.json").read_text())
            self.assertEqual(info["version"], dist.VERSION + "rc1")
            self.assertEqual(info["channel"], "candidate")
            self.assertFalse((src / "fixture").exists())
            binary = tmp / "fixture-program"
            binary.write_bytes(b"rc1")
            identity = f"cuckoocue-candidate/linux/x86_64/1/{info['version']}/{info['trust']}"
            original = subprocess.check_output

            def command(cmd, **kwargs):
                return identity if cmd[0] == binary else original(cmd, **kwargs)

            with patch.object(subprocess, "check_output", command):
                pack_native_preview.pack(binary, tmp / "fixture", tmp / "feed", info["version"], channel="candidate")
                with self.assertRaises(ValueError):
                    pack_native_preview.pack(binary, tmp / "fixture", tmp / "other", info["version"], channel="stable")
            self.assertEqual(json.loads((tmp / "feed/manifest.json").read_bytes())["channel"], "candidate")
            for file, text in [("native-linux/cuckoocue-server-rc.service","User=cuckoocue-server-rc"),
                               ("native_mac.py","org.cuckoocue.server.rc"),
                               ("native-windows/Setup.iss","CuckooCue.Server.RC"),
                               ("native-windows/Service.cs","CuckooCueServerRC"),
                               ("native_feed.py",'CHANNEL = "candidate"')]:
                self.assertIn(text, (src / "tools" / file).read_text(encoding="utf-8"))
