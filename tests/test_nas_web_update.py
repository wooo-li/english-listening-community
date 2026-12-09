import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if sys.platform == "win32":
    raise unittest.SkipTest("NAS update service runs in a Linux container")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from nas_update_service import IMAGE, prepare_project


class NasUpdateTests(unittest.TestCase):
    def test_reimport_keeps_accepted_digest_and_household_volume(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model = {"name": "family-runtime", "services": {"listening-service": {}},
                     "volumes": {"data": {}}}
            initial = IMAGE + ":3.0.6"
            with patch("nas_update_service.command", return_value=json.dumps(model)) as config:
                prepare_project(root, "family", initial)
                definition = json.loads((root / "compose.yaml").read_bytes())
                self.assertEqual(definition["volumes"]["data"]["name"], "family_data")
                self.assertEqual(definition["services"]["listening-service"]["image"], "${EL_IMAGE:?}")
                pin = root / ".env"
                self.assertEqual(pin.read_text(), "EL_IMAGE=" + initial + "\n")
                accepted = "EL_IMAGE=" + IMAGE + ":3.0.7@sha256:" + "a" * 64 + "\n"
                pin.write_text(accepted)
                prepare_project(root, "family", initial)
                self.assertEqual(pin.read_text(), accepted)
                config.assert_called_once()
                with self.assertRaises(ValueError):
                    prepare_project(root, "another", initial)
                pin.unlink()
                with self.assertRaises(ValueError):
                    prepare_project(root, "family", initial)
                self.assertFalse(pin.exists())

    def test_rejects_custom_bootstrap_and_project_names(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, image in (("family", "elsewhere:latest"), ("../other", IMAGE + ":3.0.6")):
                with self.assertRaises(ValueError):
                    prepare_project(root, name, image)
            self.assertEqual(list(root.iterdir()), [])
