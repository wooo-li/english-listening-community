import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from listening import first_run


class FirstRunTests(unittest.TestCase):
    def test_manual_address(self):
        self.assertEqual(first_run.endpoint("music.local"), "http://music.local:8095")
        self.assertEqual(first_run.endpoint("http://127.0.0.1:8095"), "http://127.0.0.1:8095")
        for value in ("file:///data/config.json", "http://name:secret@music.local", "http://169.254.1.2",
                      "http://music.local/api", "http://music.local/#fragment"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                first_run.endpoint(value)

    def test_configuration_created_once_and_private(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "audio").mkdir()
            path = root / "data" / "config.json"
            path.parent.mkdir()
            config = dict(auth_mode="local", ma_url="http://music.local:8095", public_url="http://localhost:19098",
                          provider_id="builtin", ma_token="unit-test", data_dir=str(path.parent), audio_root=str(root / "audio"))
            with patch.object(first_run, "DATA", path.parent), patch.object(first_run, "CONFIG", path):
                first_run.save_config(config)
                with self.assertRaises(FileExistsError):
                    first_run.save_config(dict(config, ma_token="different"))
                self.assertEqual(json.loads(path.read_text()), config)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(list(path.parent.iterdir()), [path])
