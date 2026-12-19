"""Run the shipped script against a temporary project and a recording Docker stub."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


@unittest.skipUnless(os.name == "posix", "POSIX Compose upgrade")
class ManualUpgrade(unittest.TestCase):
    def run_kit(self, installed, target, *, replace=False, payload=None):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        kit = root / "kit"
        tools = kit / "tools"
        tools.mkdir(parents=True)
        script = tools / "upgrade-compose.sh"
        script.write_bytes((Path(__file__).resolve().parents[1] / "tools" / script.name).read_bytes())
        (tools / "pre_upgrade.py").touch()
        image = f"ghcr.io/wooo-li/cuckoocue:{target}@sha256:" + "a"*64
        (kit / "release-image.txt").write_text(image + "\n")
        settings = root / ".env"
        settings.write_text("TZ=UTC\nEL_IMAGE=old\n")
        docker = root / "docker"
        docker.write_text("""#!/bin/sh
echo "$*" >>calls
case "$*" in
"compose ps -q listening-service") if test -f changed; then echo other; else echo first; fi ;;
"compose config --images listening-service") echo ghcr.io/wooo-li/cuckoocue:5.0.0 ;;
"exec first python -m listening --version") printf '%s\\n' "$OLD" ;;
"pull "*) if test "$CHANGE" = yes; then touch changed; fi ;;
"run "*) echo "$PAYLOAD" ;;
"exec -i first python -") cat >/dev/null ;;
"compose --env-file "*) cat kit/release-image.txt ;;
"compose up "*) touch restarted ;;
"compose exec -T listening-service python -m listening --version") echo "$PAYLOAD" ;;
*) exit 42 ;;
esac
""")
        docker.chmod(0o700)
        result = subprocess.run(["/bin/sh", script], cwd=root, capture_output=True,
            env=dict(PATH=f"{root}:/usr/bin:/bin", OLD=installed, PAYLOAD=payload or target,
                     CHANGE="yes" if replace else "no"))
        if (root / "restarted").exists():
            self.assertEqual(settings.read_text(), "TZ=UTC\n\nEL_IMAGE="+image+"\n")
            self.assertEqual(len(list(root.glob(".env-before-*"))), 1)
            self.assertEqual(result.returncode, 0)
            return "updated"
        self.assertEqual(settings.read_text(), "TZ=UTC\nEL_IMAGE=old\n")
        self.assertFalse(list(root.glob(".env-*")))
        calls = (root / "calls").read_text() if (root / "calls").exists() else ""
        self.assertNotIn("exec -i", calls)
        if not replace and not payload:
            self.assertNotIn("pull ", calls)
        return "same" if not result.returncode else "refused"

    def test_only_forward_in_same_line(self):
        for old, new in [("3.0.10", "5.0.0"), ("5.0.1", "5.0.0"), ("5.10.1", "5.9.99"),
                         ("unknown", "5.0.0"), ("", "5.0.1"), ("5.0.0", "5.0.1.dev1"),
                         ("5.0.0\n5.0.1", "5.0.2")]:
            with self.subTest(old=old, new=new):
                self.assertEqual(self.run_kit(old, new), "refused")
        self.assertEqual(self.run_kit("5.0.0", "5.0.0"), "same")
        for old, new in [("5.0.0", "5.0.1"), ("5.0.9", "5.0.10"), ("3.0.10", "3.1.0")]:
            self.assertEqual(self.run_kit(old, new), "updated")

    def test_recheck_after_pull(self):
        self.assertEqual(self.run_kit("5.0.0", "5.0.1", replace=True), "refused")
        self.assertEqual(self.run_kit("5.0.0", "5.0.1", payload="5.0.2"), "refused")
