"""Offline installation artifacts must be portable and avoid leaking credentials."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("installation_setup", ROOT / "tools/setup.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.config_path = self.directory / "settings.json"
        self.settings = {
            "ma_url": "http://ma.local:8095", "ma_token": "fixture-ma-private-token",
            "ha_url": "http://ha.local:8123", "public_url": "http://listening.local:8098",
            "player_id": "fixture-player", "provider_id": "fixture-filesystem",
            "audio_root": "/media/nonexistent-fixture-audio", "data_dir": "/data",
            "timezone": "UTC", "mqtt": {
                "host": "mqtt.local", "port": 1883, "username": "fixture-broker-user",
                "password": "fixture-broker-private-password"}}
        self.save()

    def save(self):
        self.config_path.write_text(json.dumps(self.settings))

    def test_container_paths_do_not_need_to_exist_on_the_operator_host(self):
        config = setup.load_config(self.config_path)
        self.assertEqual(config.audio_root, Path(self.settings["audio_root"]))
        with self.assertRaises(ValueError):
            setup.load_config(self.config_path, self.directory / "missing")
        audio = self.directory / "audio"
        audio.mkdir()
        self.assertEqual(setup.load_config(self.config_path, audio).audio_root, config.audio_root)

    def test_generated_ha_artifacts_preserve_legacy_identity_and_exclude_credentials(self):
        files = setup.ha_artifacts(setup.load_config(self.config_path), self.directory / "out")
        dashboard = json.loads(files[self.directory / "out/listening-dashboard.yaml"])
        cards = [view["sections"][0]["cards"][0] for view in dashboard["views"][:3]]
        self.assertEqual([card["state_entity"] for card in cards],
                         [f"sensor.el_plan_{number}_state" for number in range(1, 4)])
        self.assertTrue(all(card["topic_prefix"] == "english_listening" for card in cards))
        self.assertTrue(all(card["content_url"] == self.settings["public_url"] for card in cards))
        library = dashboard["views"][3]["cards"]
        self.assertEqual(library, [{"type": "custom:english-listening-library-card",
                                    "content_url": self.settings["public_url"]}])
        joined = b"".join(files.values()).decode()
        self.assertNotIn(self.settings["ma_token"], joined)
        self.assertNotIn(self.settings["mqtt"]["password"], joined)
        self.assertNotIn("__IMPORT_URL__", joined)
        self.assertNotIn(self.directory / "out/configuration.yaml", files)

    def test_instance_id_and_explicit_topic_prefix_match_backend_discovery(self):
        self.settings["mqtt"].update(instance_id="study", prefix="family/study")
        self.save()
        files = setup.ha_artifacts(setup.load_config(self.config_path), self.directory / "out")
        dashboard = json.loads(files[self.directory / "out/listening-dashboard.yaml"])
        card = dashboard["views"][0]["sections"][0]["cards"][0]
        self.assertEqual(card["state_entity"], "sensor.el_study_plan_1_state")
        self.assertEqual(card["topic_prefix"], "family/study")

    def test_generation_is_idempotent_and_refuses_all_writes_on_conflict(self):
        output = self.directory / "out"
        files = setup.ha_artifacts(setup.load_config(self.config_path), output)
        self.assertEqual(len(setup.write_artifacts(files)), 3)
        stamps = {path: path.stat().st_mtime_ns for path in files}
        self.assertEqual(setup.write_artifacts(files), [])
        self.assertEqual({path: path.stat().st_mtime_ns for path in files}, stamps)
        resource = output / "listening-resources.yaml"
        resource.write_text("user edits")
        new_file = output / "new-file"
        with self.assertRaises(ValueError):
            setup.write_artifacts({new_file: b"new", resource: b"replacement"})
        self.assertFalse(new_file.exists())
        self.assertEqual(resource.read_text(), "user edits")
        self.assertEqual(setup.write_artifacts({resource: b"replacement"}, force=True), [str(resource)])

    def test_output_symlinks_are_not_followed(self):
        original = self.directory / "original"
        original.write_text("private")
        link = self.directory / "link"
        link.symlink_to(original)
        with self.assertRaises(ValueError):
            setup.write_artifacts({link: b"replacement"}, force=True)
        self.assertEqual(original.read_text(), "private")

    def test_cli_runs_from_outside_checkout_and_reports_validation_errors_without_secrets(self):
        result = subprocess.run([sys.executable, str(ROOT / "tools/setup.py"), "check",
                                 "--config", str(self.config_path)], cwd=self.directory,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["valid"])
        self.settings["ma_url"] = "invalid://fixture-ma-private-token"
        self.save()
        result = subprocess.run([sys.executable, str(ROOT / "tools/setup.py"), "check",
                                 "--config", str(self.config_path)], cwd=self.directory,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn(self.settings["ma_token"], result.stdout + result.stderr)

    def test_cli_rejects_removed_proxy_command_without_writing_output(self):
        output = self.directory / "proxy-output"
        result = subprocess.run([sys.executable, str(ROOT / "tools/setup.py"), "proxy",
                                 "--output", str(output)], cwd=self.directory,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("invalid choice", result.stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
