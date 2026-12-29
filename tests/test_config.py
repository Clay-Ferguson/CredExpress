import os
import unittest

from credexpress import config
from credexpress.config import Settings


class Config(unittest.TestCase):
    def setUp(self):
        self.assertTrue(config.CONFIG_PATH.startswith(os.environ["HOME"]))
        self.addCleanup(self.remove)

    def remove(self):
        if os.path.exists(config.CONFIG_PATH):
            os.unlink(config.CONFIG_PATH)

    def write(self, body):
        os.makedirs(os.path.dirname(config.CONFIG_PATH), exist_ok=True)
        with open(config.CONFIG_PATH, "wb") as handle:
            handle.write(body)

    def test_first_run(self):
        self.assertEqual(config.load_settings(), (Settings(), None))
        self.assertIsNotNone(config.problem(Settings()))

    def test_round_trip(self):
        for folder in ("/tmp/a: 'b' \"c\"", "/tmp/ünï", "/tmp/#x"):
            with self.subTest(folder):
                config.save_settings(Settings(folder, True))
                self.assertEqual(config.load_settings(), (Settings(folder, True), None))

    def test_broken_files_are_reported(self):
        for body in (b"data_dir: [", b"- a\n- b\n", b"\xff\xfe"):
            with self.subTest(body=body):
                self.write(body)
                settings, error = config.load_settings()
                self.assertEqual(settings, Settings())
                self.assertTrue(error)

    def test_wrong_types_are_ignored(self):
        self.write(b"data_dir: 5\nquoting_checked: 'yes'\n")
        self.assertEqual(config.load_settings(), (Settings(), None))

    def test_problem(self):
        self.assertIsNone(config.problem(Settings("/tmp")))
        self.assertIn("does not exist", config.problem(Settings("/nonexistent")) or "")

    def test_another_folder_needs_the_quoting_check_again(self):
        settings = Settings("/a", True)
        self.assertTrue(settings.with_data_dir("/a").quoting_checked)
        self.assertFalse(settings.with_data_dir("/b").quoting_checked)
