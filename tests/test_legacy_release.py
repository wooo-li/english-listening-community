"""Exercise the published client's actual queue behavior when full history is available."""
from pathlib import Path
import subprocess
import tempfile
import time
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch
from contextlib import closing
import sys

REV = "7840d25667be487425ea4ea4e8a40f0b09614337"


class Legacy(unittest.IsolatedAsyncioTestCase):
    async def test_published_client_queues_cross_major_but_preview_has_no_legacy_kit(self):
        root = Path(__file__).resolve().parents[1]
        if not (root / ".git").exists() or subprocess.run(
                ["git", "cat-file", "-e", REV], cwd=root, capture_output=True).returncode:
            self.skipTest("requires stable history")

        def module(name):
            raw = subprocess.check_output(["git", "show", REV + ":listening/" + name + ".py"], cwd=root)
            mod = types.ModuleType("listening." + name)
            mod.__package__ = "listening"
            exec(compile(raw, name, "exec"), mod.__dict__)
            return mod

        with patch("listening.__version__", "3.0.10"):
            old = module("releases")
            with patch.dict(sys.modules, {"listening.releases": old}):
                worker = module("upgrade")
        with tempfile.TemporaryDirectory() as tmp, closing(module("store").Store(Path(tmp) / "db")) as db:
            db.set(worker.HEARTBEAT, time.time())
            request = Mock(app={"store": db}, json=AsyncMock(return_value={"version": "5.0.0"}))
            self.assertEqual(old.compare_release("3.0.10", "5.0.0"), "new")
            self.assertEqual((await worker.start(request)).status, 202)
            self.assertEqual(db.get(worker.JOB)["phase"], "queued")
        workflow = (root / ".github/workflows/native-preview.yml").read_text()
        self.assertNotIn("gh release", workflow)
        self.assertNotIn("CuckooCue-Compose-", workflow)
