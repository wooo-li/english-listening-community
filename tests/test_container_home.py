import os
from pathlib import Path
import tempfile
import unittest
from cuckoocue.container_home import household, MARK


@unittest.skipUnless(os.name == "posix", "Container volume")
class ContainerHomeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.database = self.root / "listening.sqlite3"

    def test_unmarked_history_never_claimed(self):
        self.database.write_bytes(b"legacy")
        for wizard in (True, False):
            with self.assertRaises(ValueError), household(self.root, wizard=wizard):
                self.fail()
            self.assertEqual(list(self.root.iterdir()), [self.database])
            self.assertEqual(self.database.read_bytes(), b"legacy")

    def test_manual_initial_config_and_exclusion(self):
        (self.root / "config.json").write_text("{}")
        with self.assertRaises(ValueError), household(self.root, wizard=True):
            self.fail()
        with household(self.root):
            self.database.write_bytes(b"progress")
            with self.assertRaises(BlockingIOError), household(self.root):
                self.fail()
        with household(self.root, wizard=True):
            self.assertEqual(self.database.read_bytes(), b"progress")
        (self.root / "config.json").unlink()
        with self.assertRaises(ValueError), household(self.root, wizard=True):
            self.fail()

    def test_new_wizard_reopens_after_interruption(self):
        for _ in range(2):
            with household(self.root, wizard=True):
                self.assertTrue((self.root / MARK).is_dir())
