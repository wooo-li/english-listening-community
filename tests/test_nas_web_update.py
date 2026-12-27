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

    def test_legacy_state_rejected_before_recreation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = "EL_IMAGE=" + IMAGE + ":3.0.10\n"
            (root / ".env").write_text(old)
            with patch("nas_update_service.command") as docker:
                with self.assertRaises(ValueError):
                    prepare_project(root, "same", IMAGE + ":5.0.0")
                docker.assert_not_called()
            self.assertEqual((root / ".env").read_text(), old)
            self.assertFalse((root / "compose.yaml").exists())

    def test_proxy_is_resolved_at_runtime_not_written_to_the_saved_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = {"name": "home-v5-runtime", "services": {"listening-service": {
                "environment": {"CC_UPDATE_PROXY": "http://user:private@proxy.invalid", "TZ":"UTC"}}},
                "volumes": {"data": {}}}
            with patch("nas_update_service.command", return_value=json.dumps(model)):
                prepare_project(root, "home", IMAGE + ":5.0.1")
            text = (root / "compose.yaml").read_text()
            self.assertNotIn("private", text)
            env = json.loads(text)["services"]["listening-service"]["environment"]
            self.assertEqual(env["CC_UPDATE_PROXY"], "${CC_UPDATE_PROXY:-}")
            self.assertEqual(env["TZ"], "UTC")
            self.assertEqual(env["NO_PROXY"], "${NO_PROXY:-}")

    def test_new_major_keeps_own_pin_and_volume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model = {"name": "home-v5-runtime", "services": {"listening-service": {}},
                     "volumes": {"data": {}}}
            with patch("nas_update_service.command", return_value=json.dumps(model)) as docker:
                prepare_project(root, "home", IMAGE + ":5.0.0")
                self.assertIn("home-v5-runtime", docker.call_args.args)
                pin = "EL_IMAGE=" + IMAGE + ":5.0.1@sha256:" + "a"*64 + "\n"
                (root / ".env").write_text(pin)
                prepare_project(root, "home", IMAGE + ":5.0.0")
                self.assertEqual((root / ".env").read_text(), pin)
                stored = json.loads((root / "compose.yaml").read_text())
                self.assertEqual(stored["volumes"]["data"]["name"], "home_v5_data")
                stored["volumes"]["data"]["name"] = "home_data"
                (root / "compose.yaml").write_text(json.dumps(stored))
                with self.assertRaises(ValueError):
                    prepare_project(root, "home", IMAGE + ":5.0.0")
                docker.assert_called_once()
