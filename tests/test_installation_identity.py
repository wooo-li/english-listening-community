import json
from pathlib import Path
import tempfile
import unittest

from cuckoocue.installation import Installation
from cuckoocue.native import deployment_for
from listening.config import Config
from listening.store import Store


def provision(root, state="."):
    (root / "settings.json").write_text(json.dumps(dict(
        identity="a"*64, family=False, state=state, new_instance=True)))
    (root / "config.json").write_text(json.dumps(dict(
        ma_url="http://127.0.0.1:8095", ma_token="test-only", auth_mode="local",
        public_url="http://127.0.0.1:19098", port=19098, provider_id="builtin", data_dir=state)))
    return Installation.load(root).verify(initialize=True)


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def test_custom_layout_reopens_original_progress(self):
        first = provision(self.root, "private")
        store = Store(first.database)
        store.set("progress", 13)
        store.close()
        reopened = Installation.load(self.root).verify()
        db = Store(reopened.database)
        self.addCleanup(db.close)
        self.assertEqual(db.get("progress"), 13)
        self.assertFalse((self.root / "listening.sqlite3").exists())

    def test_changed_config_rejected_before_open_but_cli_supported(self):
        first = provision(self.root)
        cfg = json.loads(first.config.read_text())
        first.config.write_text(json.dumps(dict(cfg, data_dir="private")))
        with self.assertRaises(ValueError):
            Installation.load(self.root)
        self.assertFalse((self.root / "private").exists())
        cli = Config.load(first.config, deployment=deployment_for(first.config))
        self.assertEqual(cli.data_dir, self.root / "private")

    def test_replaced_or_lost_database_fails_closed(self):
        first = provision(self.root)
        settings = self.root / "settings.json"
        settings.write_text(json.dumps(dict(json.loads(settings.read_text()), identity="b"*64)))
        with self.assertRaises(ValueError):
            Installation.load(self.root).verify(initialize=True)
        first.database.rename(self.root / "parked")
        with self.assertRaises(ValueError):
            Installation.load(self.root).verify(initialize=True)
        self.assertFalse(first.database.exists())

    def test_stable_publish_is_limited_to_maintenance_tags(self):
        from listening.releases import compare_release
        self.assertEqual(compare_release("3.0.10", "5.0.0"), "new")
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/release-image.yml"
        self.assertIn("tags: ['v3.*.*']", workflow.read_text())
