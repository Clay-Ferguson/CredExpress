import os
import stat
import subprocess
import sys
import unittest
from unittest import mock

from credexpress import gpg, store
from credexpress.entries import parse

from .helpers import PASSWORD, SECRET, TEXT, WithDataDir

NEW = TEXT + ">New, dave, FAKE-new\u00a0pw\n"


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


class Loading(WithDataDir):
    def test_text_comes_back_exactly(self):
        loaded = store.load(self.path, PASSWORD)
        self.assertEqual(loaded.text, TEXT)
        self.assertEqual(loaded.raw, self.raw())
        self.assertNotIn("FAKE", repr(loaded))

    def test_only_line_endings_are_changed(self):
        self.write("a\r\nb\rc\n\u00a0\x0c\u2028d")
        self.assertEqual(store.load(self.path, PASSWORD).text, "a\nb\nc\n\u00a0\x0c\u2028d")

    def test_text_that_is_not_utf8_is_refused_without_quoting_it(self):
        with open(self.path, "wb") as handle:
            handle.write(gpg.encrypt(b">A, b, FAKE-\xff\xfe", PASSWORD))
        with self.assertRaises(store.StoreError) as caught:
            store.load(self.path, PASSWORD)
        self.assertNotIn("FAKE", str(caught.exception))
        self.assertTrue(caught.exception.__suppress_context__)

    def test_missing_file(self):
        os.unlink(self.path)
        self.assertFalse(store.has_creds(self.path))
        with self.assertRaises(store.StoreError):
            store.load(self.path, PASSWORD)

    def test_unencrypted_file_is_noticed(self):
        self.assertIsNone(store.plain_file(self.path))
        plain = os.path.join(self.dir, "creds.md")
        open(plain, "w").close()
        self.assertEqual(store.plain_file(self.path), plain)

    def test_a_folder_named_like_the_file_is_not_an_unencrypted_file(self):
        os.mkdir(os.path.join(self.dir, "work"))
        self.assertIsNone(store.plain_file(os.path.join(self.dir, "work.gpg")))


class Creating(WithDataDir):
    def test_starter_file(self):
        os.unlink(self.path)
        store.create(self.path, PASSWORD)
        self.assertEqual(self.names(), ["creds.md.gpg"])
        self.assertEqual(mode(self.path), 0o600)
        text = store.load(self.path, PASSWORD).text
        self.assertEqual(text, store.STARTER_TEXT)
        self.assertEqual(parse(text), parse(""))

    def test_the_example_becomes_an_entry_as_the_comment_says(self):
        example = store.STARTER_TEXT.splitlines()[-1]
        self.assertEqual(parse(example[2:]).entries[0].service, "Example Service")

    def test_never_replaces_a_file(self):
        before = self.raw()
        with self.assertRaises(store.AlreadyExists):
            store.create(self.path, "other")
        self.assertEqual(self.raw(), before)

    def test_never_replaces_a_dangling_link(self):
        os.unlink(self.path)
        os.symlink("/nonexistent/creds", self.path)
        self.assertTrue(store.has_creds(self.path))
        with self.assertRaises(store.AlreadyExists):
            store.create(self.path, PASSWORD)


class Saving(WithDataDir):
    def save(self, text=NEW):
        return store.save(self.path, self.before, text, PASSWORD)

    def setUp(self):
        super().setUp()
        self.before = self.raw()

    def backups(self):
        return [name for name in self.names() if name.startswith("bak/")]

    def assert_untouched(self):
        self.assertEqual(self.raw(), self.before)
        self.assertEqual([n for n in self.names() if n.endswith(".tmp")], [])

    def test_saves_and_backs_up(self):
        raw = self.save()
        self.assertEqual(raw, self.raw())
        self.assertEqual(store.load(self.path, PASSWORD).text, NEW)
        (backup,) = self.backups()
        self.assertRegex(backup, r"^bak/creds\.md\.gpg-\d+$")
        backup = os.path.join(self.dir, backup)
        with open(backup, "rb") as handle:
            self.assertEqual(handle.read(), self.before)
        self.assertEqual(self.names(), [os.path.relpath(backup, self.dir), "creds.md.gpg"])
        self.assertEqual(mode(self.path), 0o600)
        self.assertEqual(mode(backup), 0o600)
        self.assertEqual(mode(os.path.dirname(backup)), 0o700)

    def test_an_existing_backup_folder_keeps_its_mode(self):
        os.mkdir(os.path.join(self.dir, "bak"), 0o755)
        os.chmod(os.path.join(self.dir, "bak"), 0o755)
        self.save()
        self.assertEqual(mode(os.path.join(self.dir, "bak")), 0o755)

    def test_saves_in_the_same_second_keep_every_backup(self):
        with mock.patch.object(store.time, "time", return_value=1000.5):
            for text in ("a", "b", "c"):
                self.before = self.save(text)
        names = [f"bak/creds.md.gpg-1000{end}" for end in ("", "-2", "-3")]
        self.assertEqual(self.backups(), names)

    def test_files_in_one_folder_keep_their_backups_apart(self):
        first, self.path = self.path, os.path.join(self.dir, "my work.gpg")
        os.rename(first, self.path)
        with mock.patch.object(store.time, "time", return_value=1000.5):
            self.save()
        self.assertEqual(self.names(), ["bak/my work.gpg-1000", "my work.gpg"])

    def test_changed_on_disk(self):
        self.write("someone else's")
        theirs = self.raw()
        with self.assertRaises(store.ChangedOnDisk):
            self.save()
        self.assertEqual(self.raw(), theirs)
        self.assertEqual(self.names(), ["creds.md.gpg"])

    def test_changed_on_disk_while_saving(self):
        real, theirs = store._back_up, b"theirs"

        def back_up(*args):
            real(*args)
            with open(self.path, "wb") as handle:
                handle.write(theirs)

        with (
            mock.patch.object(store, "_back_up", back_up),
            self.assertRaises(store.ChangedOnDisk),
        ):
            self.save()
        self.assertEqual(self.raw(), theirs)
        self.assertEqual([n for n in self.names() if n.endswith(".tmp")], [])

    def test_failed_backup_means_no_save(self):
        # A file where the folder should be.
        open(os.path.join(self.dir, "bak"), "w").close()
        with self.assertRaises(store.StoreError):
            self.save()
        self.assert_untouched()

    def test_a_failure_at_any_step_leaves_the_original(self):
        full = OSError(28, "No space left on device")
        steps = {
            "encrypt": (store.gpg, "encrypt", gpg.GpgError("x")),
            "check": (store.gpg, "decrypt", gpg.GpgError("x")),
            "temp file": (store.tempfile, "mkstemp", full),
            "sync": (store.os, "fsync", full),
            "backup": (store, "_back_up", full),
            "replace": (store.os, "replace", full),
        }
        for name, (where, what, error) in steps.items():
            with (
                self.subTest(name),
                mock.patch.object(where, what, side_effect=error),
                self.assertRaises((store.StoreError, gpg.GpgError)),
            ):
                self.save()
            self.assert_untouched()

    def test_encryption_that_does_not_round_trip_is_not_saved(self):
        with (
            mock.patch.object(store.gpg, "decrypt", return_value=b"different"),
            self.assertRaises(store.StoreError),
        ):
            self.save()
        self.assert_untouched()
        self.assertEqual(self.backups(), [])

    def test_unsaveable_text(self):
        with self.assertRaises(store.StoreError):
            self.save("FAKE \ud800")
        self.assert_untouched()

    def test_a_folder_that_cannot_be_synced_still_counts_as_saved(self):
        real = store._sync_dir

        def sync(path):
            if path == os.path.realpath(self.dir):
                raise OSError(22, "Invalid argument")
            real(path)

        with mock.patch.object(store, "_sync_dir", sync):
            self.assertEqual(self.save(), self.raw())

    def test_symlink_is_followed(self):
        elsewhere = os.path.join(self.dir, "elsewhere")
        os.mkdir(elsewhere)
        real = os.path.join(elsewhere, "real.gpg")
        os.rename(self.path, real)
        os.symlink(real, self.path)
        self.save()
        self.assertTrue(os.path.islink(self.path))
        self.assertEqual(store.load(self.path, PASSWORD).text, NEW)
        self.assertEqual(os.listdir(elsewhere), ["real.gpg"])

    def test_nothing_unencrypted_is_written(self):
        self.save()
        for name in self.names():
            with open(os.path.join(self.dir, name), "rb") as handle:
                data = handle.read()
            for secret in (SECRET, "FAKE", "gh-pass", "Example Bank"):
                self.assertNotIn(secret.encode(), data)


class Locking(unittest.TestCase):
    def test_one_editor_at_a_time(self):
        first, second = store.EditLock(), store.EditLock()
        first.acquire()
        with self.assertRaises(store.EditorBusy):
            second.acquire()
        first.release()
        second.acquire()
        second.release()

    def test_released_when_the_holder_is_killed(self):
        code = (
            "import sys, time; from credexpress.store import EditLock\n"
            "lock = EditLock(); lock.acquire(); print('held', flush=True); time.sleep(30)"
        )
        with subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE) as holder:
            assert holder.stdout is not None
            self.assertEqual(holder.stdout.readline(), b"held\n")
            lock = store.EditLock()
            with self.assertRaises(store.EditorBusy):
                lock.acquire()
            holder.kill()
            holder.wait()
            lock.acquire()
            lock.release()
