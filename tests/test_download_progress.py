"""Real store, controlled clock, no Docker or network."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from listening import upgrade
from listening.store import Store


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch("time.time", return_value=1000))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "fixture.sqlite3"
        self.store = self.enterContext(closing(Store(self.path)))
        self.key = dict(id="job", version="5.1.2")
        self.store.set(upgrade.JOB, dict(self.key, phase="checking"))
        self.report(phase="downloading")

    def report(self, **fields):
        upgrade.exchange(self.store, dict(self.key, **fields))

    def tick(self, seconds, **fields):
        self.clock.return_value += seconds
        self.report(**fields)

    def sample(self, seconds, received, component="server", total=None):
        self.tick(seconds, progress=dict(component=component, received=received, total=total))

    def timing(self):
        return upgrade.snapshot(self.store)["download"]

    def test_window_ignores_polling_and_recovers_from_storage(self):
        self.assertEqual(self.timing(), dict(elapsed=0, bytes_per_second=None, live=True, quiet=False))
        self.sample(1, 100)
        self.assertIsNone(self.timing()["bytes_per_second"])
        self.sample(3, 3100)
        self.assertEqual(self.timing()["bytes_per_second"], 1000)
        with closing(Store(self.path)) as other:
            self.assertEqual(upgrade.snapshot(other)["download"], self.timing())
        self.tick(3)
        self.assertEqual(self.timing()["bytes_per_second"], 500)
        self.sample(5, 3900)
        self.assertEqual(self.timing()["bytes_per_second"], 100)
        self.assertNotIn("download", self.store.get(upgrade.JOB))
        self.assertEqual(self.timing()["elapsed"], 12)
        self.clock.return_value += 11
        self.assertIsNone(self.timing()["bytes_per_second"])

    def test_silence_is_not_a_dead_worker_and_duplicates_are_not_progress(self):
        self.sample(0, 120)
        self.tick(30)
        self.sample(29, 120)
        self.assertFalse(self.timing()["quiet"])
        self.tick(1)
        self.assertTrue(self.timing()["quiet"])
        self.assertTrue(self.timing()["live"])
        self.sample(1, 121)
        self.assertFalse(self.timing()["quiet"])
        self.clock.return_value += 60
        self.assertFalse(self.timing()["live"])
        self.assertFalse(self.timing()["quiet"])
        self.assertIsNone(self.timing()["bytes_per_second"])
        self.report()
        self.assertTrue(self.timing()["quiet"])

    def test_no_byte_reports_or_finished_cached_file(self):
        self.tick(30)
        self.tick(30)
        self.assertTrue(self.timing()["quiet"])
        self.assertNotIn("received", upgrade.snapshot(self.store)["job"])
        self.sample(1, 65536, "updater", 65536)
        self.tick(35)
        self.tick(35)
        self.assertFalse(self.timing()["quiet"])
        self.assertIsNone(self.timing()["bytes_per_second"])
        self.report(phase="backup")
        self.assertNotIn("download", upgrade.snapshot(self.store))

    def test_component_retry_and_counter_reset_keep_only_elapsed(self):
        self.sample(1, 100, "updater", 1000)
        self.sample(2, 900, "updater", 1000)
        self.assertEqual(self.timing()["bytes_per_second"], 400)
        self.sample(2, 1500)
        self.assertIsNone(self.timing()["bytes_per_second"])
        self.sample(2, 1800)
        self.assertEqual(self.timing()["bytes_per_second"], 150)
        self.tick(1, network=dict(stage="image", reason="timeout", attempts=1))
        job = upgrade.snapshot(self.store)["job"]
        self.assertIn("network", job)
        self.assertNotIn("received", job)
        self.sample(2, 3000)
        self.assertNotIn("network", upgrade.snapshot(self.store)["job"])
        self.assertIsNone(self.timing()["bytes_per_second"])
        self.sample(2, 120)
        self.assertIsNone(self.timing()["bytes_per_second"])
        self.sample(2, 200)
        self.assertEqual(self.timing()["bytes_per_second"], 40)
        self.assertEqual(self.timing()["elapsed"], 14)

    def test_clock_correction_and_replacement_job(self):
        self.sample(0, 100)
        self.sample(3, 350)
        self.clock.return_value = 999
        self.assertEqual(self.timing(), dict(elapsed=0, bytes_per_second=None, live=False, quiet=False))
        self.store.set(upgrade.JOB, dict(self.key, phase="downloading", attempt="another"))
        self.assertNotIn("download", upgrade.snapshot(self.store))
        self.store.set(upgrade.JOB, dict(self.key, phase="checking", id="new"))
        self.key["id"] = "new"
        self.tick(10, phase="downloading")
        self.assertEqual(self.timing()["elapsed"], 0)
        self.assertNotIn("received", upgrade.snapshot(self.store)["job"])
