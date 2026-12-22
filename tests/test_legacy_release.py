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

REVISIONS = {"3.0.10": "7840d25667be487425ea4ea4e8a40f0b09614337",
             "3.0.12": "28e188161e9dbe2d4f627ea82d8bc8249d957f73"}


class Legacy(unittest.IsolatedAsyncioTestCase):
    async def test_published_3013_blocks_major_upgrade_before_queueing(self):
        await self.replay("3.0.13", "7945cc3285a26c1c7d655245b52ff20c534facf5")

    async def test_published_client_queues_cross_major_but_preview_has_no_legacy_kit(self):
        for version, revision in REVISIONS.items():
            with self.subTest(version=version):
                await self.replay(version, revision)

    async def replay(self, version, revision):
        root = Path(__file__).resolve().parents[1]
        if not (root / ".git").exists() or subprocess.run(
                ["git", "cat-file", "-e", revision], cwd=root, capture_output=True).returncode:
            self.skipTest("requires stable history")

        def module(name):
            raw = subprocess.check_output(["git", "show", revision + ":listening/" + name + ".py"], cwd=root)
            mod = types.ModuleType("listening." + name)
            mod.__package__ = "listening"
            exec(compile(raw, name, "exec"), mod.__dict__)
            return mod

        with patch("listening.__version__", version):
            old = module("releases")
            with patch.dict(sys.modules, {"listening.releases": old}):
                worker = module("upgrade")
        with tempfile.TemporaryDirectory() as tmp, closing(module("store").Store(Path(tmp) / "db")) as db:
            db.set(worker.HEARTBEAT, time.time())
            request = Mock(app={"store": db}, json=AsyncMock(return_value={"version": "5.0.0"}))
            if version == "3.0.13":
                from aiohttp import web
                self.assertEqual(old.compare_release(version, "5.0.0"), "migration")
                with self.assertRaises(web.HTTPConflict):
                    await worker.start(request)
                self.assertIsNone(db.get(worker.JOB))
                return
            self.assertEqual(old.compare_release(version, "5.0.0"), "new")
            self.assertEqual((await worker.start(request)).status, 202)
            self.assertEqual(db.get(worker.JOB)["phase"], "queued")
        import io
        import json
        raw = subprocess.check_output(["git", "show", revision + ":tools/compose_update_worker.py"], cwd=root)
        legacy = types.ModuleType("compose_update_worker")
        legacy.__file__ = "compose_update_worker.py"
        exec(compile(raw, legacy.__file__, "exec"), legacy.__dict__)
        from tools import release_gate_v5 as gate
        names = {name for target in gate.PLATFORMS for name in gate.files_for(target, gate.VERSION)}
        names.update({gate.WEB, gate.MANUAL, gate.MANIFEST, f"CuckooCue-Server-Compose-{gate.VERSION}.zip"})
        for prerelease, draft, assets in ((False, False, [{"name": name} for name in names]),
                                           (True, False, []), (False, True, []), (False, False, []),
                                           (False, False, [{"name": "native-preview.zip"}])):
            release = dict(tag_name="v5.0.0", prerelease=prerelease, draft=draft, assets=assets)
            with patch.object(legacy, "urlopen", return_value=io.BytesIO(json.dumps(release).encode())) as get:
                with self.assertRaises((ValueError, StopIteration)):
                    legacy.published_target("5.0.0")
                get.assert_called_once()
        with patch.object(legacy, "urlopen", side_effect=OSError("offline")), self.assertRaises(OSError):
            legacy.published_target("5.0.0")
        workflow = (root / ".github/workflows/native-preview.yml").read_text()
        self.assertNotIn("gh release", workflow)
        self.assertNotIn("CuckooCue-Compose-", workflow)
