import os
import tempfile
import unittest
from unittest import mock

from credexpress import config
from credexpress.config import Settings


class WithConfig(unittest.TestCase):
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


class Config(WithConfig):
    def test_first_run(self):
        self.assertEqual(config.load_settings(), (Settings(), None))
        self.assertIsNotNone(config.problem(Settings()))

    def test_round_trip(self):
        for path in ("/tmp/a: 'b' \"c\".gpg", "/tmp/ünï.gpg", "/tmp/#x.gpg"):
            with self.subTest(path):
                config.save_settings(Settings(path, True))
                self.assertEqual(config.load_settings(), (Settings(path, True), None))

    def test_broken_files_are_reported(self):
        for body in (b"creds_file: [", b"- a\n- b\n", b"\xff\xfe"):
            with self.subTest(body=body):
                self.write(body)
                settings, error = config.load_settings()
                self.assertEqual(settings, Settings())
                self.assertTrue(error)

    def test_wrong_types_are_ignored(self):
        self.write(b"creds_file: 5\nquoting_checked: 'yes'\n")
        self.assertEqual(config.load_settings(), (Settings(), None))

    def test_problem(self):
        # Missing is fine, because the Unlock screen offers to create it.
        self.assertIsNone(config.problem(Settings("/tmp/any name.gpg")))
        for path, said in (
            ("/tmp/creds.md", "must end with .gpg"),
            ("/tmp/creds.gpg.txt", "must end with .gpg"),
            ("/tmp/creds.gpg-1000", "must end with .gpg"),
            ("/tmp/.gpg", "must end with .gpg"),
            ("/tmp", "must end with .gpg"),
            ("/nonexistent/creds.gpg", "does not exist"),
        ):
            with self.subTest(path):
                self.assertIn(said, config.problem(Settings(path)) or "")
        with tempfile.TemporaryDirectory(suffix=".gpg") as folder:
            self.assertIn("is a folder", config.problem(Settings(folder)) or "")

    def test_another_file_needs_the_quoting_check_again(self):
        settings = Settings("/a.gpg", True)
        self.assertTrue(settings.with_creds_file("/a.gpg").quoting_checked)
        self.assertFalse(settings.with_creds_file("/b.gpg").quoting_checked)


class UseFile(WithConfig):
    """The file named on the command line."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(prefix="credexpress-data-")
        self.addCleanup(folder.cleanup)
        self.dir = os.path.realpath(folder.name)
        self.path = os.path.join(self.dir, "a.gpg")

    def test_it_is_saved(self):
        self.assertIsNone(config.use_file(self.path))
        self.assertEqual(config.load_settings(), (Settings(self.path, False), None))

    def test_only_another_file_needs_the_quoting_check_again(self):
        config.save_settings(Settings(self.path, True))
        config.use_file(self.path)
        self.assertEqual(config.load_settings()[0], Settings(self.path, True))
        other = os.path.join(self.dir, "b.gpg")
        config.use_file(other)
        self.assertEqual(config.load_settings()[0], Settings(other, False))

    def test_a_relative_path_is_made_absolute(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dir)
        # The shell has dealt with `~` and spaces, so here they are part of the name.
        for name in ("a.gpg", " a b.gpg", "~.gpg", "$HOME.gpg", os.fsdecode(b"\xff.gpg")):
            with self.subTest(name):
                self.assertIsNone(config.use_file(name))
                self.assertEqual(
                    config.load_settings()[0].creds_file, os.path.join(self.dir, name)
                )

    def test_a_path_that_cannot_be_used_changes_nothing(self):
        config.save_settings(Settings(self.path, True))
        for path in ("", "creds.md", self.dir, "/nonexistent/a.gpg"):
            with self.subTest(path):
                self.assertTrue(config.use_file(path))
                self.assertEqual(config.load_settings()[0], Settings(self.path, True))

    def test_a_broken_config_is_replaced(self):
        self.write(b"creds_file: [")
        self.assertIsNone(config.use_file(self.path))
        self.assertEqual(config.load_settings(), (Settings(self.path), None))

    def test_a_config_that_cannot_be_written(self):
        full = OSError(28, "No space left on device")
        with mock.patch.object(config.os, "replace", side_effect=full):
            self.assertIn("No space left", config.use_file(self.path) or "")
