"""Generated fixtures and manual harness preflight stay offline by default."""
import importlib.util
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import wave

ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


fixture = module("audio_fixture_tool", ROOT / "tools/make_audio_fixture.py")
manual = module("manual_playback_tool", ROOT / "validation/manual/real_playback.py")


class FixtureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def test_generated_audio_has_correct_duration_and_three_distinct_tones(self):
        output = self.directory / "tones"
        manifest = fixture.create_fixture(output, 1)
        self.assertTrue(manifest["generated"])
        self.assertEqual([track["filename"] for track in manifest["tracks"]], ["A.wav", "B.wav", "C.wav"])
        self.assertEqual(len({track["sha256"] for track in manifest["tracks"]}), 3)
        for track in manifest["tracks"]:
            with wave.open(str(output / track["filename"]), "rb") as audio:
                self.assertEqual((audio.getnchannels(), audio.getsampwidth(), audio.getframerate()), (1, 2, 44100))
                self.assertEqual(audio.getnframes(), 44100)
            self.assertEqual(track["duration_seconds"], 1)
        self.assertNotIn(str(self.directory), (output / "manifest.json").read_text())

    def test_existing_files_and_invalid_durations_do_not_get_silently_overwritten(self):
        output = self.directory / "tones"
        fixture.create_fixture(output, 1)
        before = (output / "A.wav").read_bytes()
        with self.assertRaises(ValueError):
            fixture.create_fixture(output, 2)
        self.assertEqual((output / "A.wav").read_bytes(), before)
        for duration in (0, 61, float("nan"), float("inf")):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                fixture.create_fixture(self.directory / "invalid", duration)
        self.assertFalse((self.directory / "invalid").exists())

    def test_manual_harness_requires_opt_in_before_config_or_network_access(self):
        result = subprocess.run([sys.executable, str(ROOT / "validation/manual/real_playback.py"),
            "--config", str(self.directory / "missing-private.json"), "--playlist-uri", "library://playlist/fixture"],
            cwd=self.directory, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("--allow-playback is required", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_invalid_production_report_destination_is_never_written_even_on_failure(self):
        audio, data = self.directory / "audio", self.directory / "state"
        audio.mkdir(); data.mkdir()
        config = self.directory / "settings.json"
        config.write_text(json.dumps({"ma_url": "http://ma.local:8095", "ma_token": "fixture-private-token",
            "ha_url": "http://ha.local:8123", "public_url": "http://listening.local:8098",
            "player_id": "fixture-player", "provider_id": "fixture-provider",
            "audio_root": str(audio), "data_dir": str(data), "timezone": "UTC"}))
        protected = data / "report.json"
        protected.write_text("must stay unchanged")
        result = subprocess.run([sys.executable, str(ROOT / "validation/manual/real_playback.py"),
            "--allow-playback", "--config", str(config), "--playlist-uri", "library://playlist/fixture",
            "--report", str(protected), "--scenarios", "eof"], cwd=self.directory, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(protected.read_text(), "must stay unchanged")
        self.assertNotIn("fixture-private-token", result.stdout + result.stderr)
        self.assertIsNone(json.loads(result.stdout)["report"])

    def test_atomic_reports_are_private_and_leave_no_partial_files(self):
        report = self.directory / "report.json"
        manual.write_report(report, {"pass": True, "cases": []})
        self.assertTrue(json.loads(report.read_text())["pass"])
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(report.stat().st_mode), 0o600)
        self.assertEqual(list(self.directory.glob(".playback-report-*")), [])


if __name__ == "__main__":
    unittest.main()
