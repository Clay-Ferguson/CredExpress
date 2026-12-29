import errno
import os
import subprocess
import tempfile
import time
import unittest
from unittest import mock

from credexpress import gpg

from .helpers import PASSWORD, TEXT, FastGpg

DATA = TEXT.encode("utf-8")


def plain_gpg(*args, data):
    """gpg as a person would run it, without any of the app's own options."""
    return subprocess.run(
        ["/usr/bin/gpg", "--batch", "--pinentry-mode", "loopback", "--no-symkey-cache"]
        + ["--passphrase", "pw", *args],
        input=data,
        capture_output=True,
        timeout=20,
    )


class Decrypting(FastGpg):
    def test_round_trip(self):
        for data in (b"", b"x", DATA, bytes(range(256)) * 12000):
            with self.subTest(size=len(data)):
                self.assertEqual(gpg.decrypt(gpg.encrypt(data, PASSWORD), PASSWORD), data)

    def test_wrong_password(self):
        with self.assertRaises(gpg.WrongPassword):
            gpg.decrypt(gpg.encrypt(DATA, PASSWORD), "wrong")

    def test_altered_file(self):
        encrypted = bytearray(gpg.encrypt(DATA, PASSWORD))
        encrypted[-10] ^= 1
        with self.assertRaises(gpg.DamagedFile):
            gpg.decrypt(bytes(encrypted), PASSWORD)

    def test_file_cut_short(self):
        encrypted = gpg.encrypt(DATA, PASSWORD)
        for size in (len(encrypted) // 2, len(encrypted) - 5):
            with self.subTest(size=size), self.assertRaises(gpg.DamagedFile):
                gpg.decrypt(encrypted[:size], PASSWORD)

    def test_file_that_was_never_encrypted(self):
        # gpg exits with 0 and prints the contents of the packed one.
        packed = plain_gpg("--store", data=DATA).stdout
        self.assertTrue(packed)
        for name, data in {"packed": packed, "text": DATA, "empty": b""}.items():
            with self.subTest(name), self.assertRaises(gpg.NotEncrypted):
                gpg.decrypt(data, PASSWORD)

    def test_works_for_someone_who_has_never_used_gpg(self):
        missing = os.path.join(os.environ["HOME"], "no-such-folder")
        with mock.patch.dict(os.environ, GNUPGHOME=missing):
            self.assertEqual(gpg.decrypt(gpg.encrypt(DATA, PASSWORD), PASSWORD), DATA)
        self.assertFalse(os.path.exists(missing))

    def test_files_are_interchangeable_with_plain_gpg(self):
        self.assertEqual(gpg.decrypt(plain_gpg("-c", data=DATA).stdout, "pw"), DATA)
        self.assertEqual(plain_gpg("-d", data=gpg.encrypt(DATA, "pw")).stdout, DATA)


class RealSettings(unittest.TestCase):
    def test_strong_settings_are_what_the_file_ends_up_with(self):
        encrypted = gpg.encrypt(DATA, "pw")
        packets = plain_gpg("--list-packets", data=encrypted).stdout.decode()
        # 9 is AES256; s2k 3 is salted and iterated; hash 10 is SHA512.
        self.assertRegex(packets, r"cipher 9,.* s2k 3, hash 10")
        self.assertIn("count 65011712", packets)


class Passwords(FastGpg):
    def test_unusable_passwords_never_reach_gpg(self):
        with mock.patch.object(gpg.subprocess, "Popen") as run:
            for bad in ("", "a\nb", "a\rb", "a\0b", "\ud800", "x" * 5000):
                with self.subTest(bad=bad[:5]), self.assertRaises(gpg.BadPassword):
                    gpg.decrypt(b"", bad)
        run.assert_not_called()

    def test_no_secret_in_arguments_or_environment(self):
        real = subprocess.Popen
        with mock.patch.object(gpg.subprocess, "Popen", side_effect=real) as run:
            gpg.decrypt(gpg.encrypt(DATA, PASSWORD), PASSWORD)
        self.assertEqual(run.call_count, 2)
        for call in run.call_args_list:
            self.assertNotIn(PASSWORD, " ".join(call.args[0]))
            self.assertNotIn("env", call.kwargs)
            self.assertNotIn("shell", call.kwargs)
        self.assertNotIn(PASSWORD, "".join(os.environ.values()))

    def test_other_programs_cannot_open_what_passes_through(self):
        """Any program of the same user can open another's pipes through /proc, and so read
        the master password on its way to gpg. It can't open sockets."""
        real = subprocess.Popen
        results = {}

        def start(*args, **kwargs):
            process = real(*args, **kwargs)
            folder = f"/proc/{process.pid}/fd"
            # gpg can't finish before each one has been tried: it is still waiting for data.
            for fd in (0, 1, 2, *kwargs["pass_fds"]):
                try:
                    os.close(os.open(f"{folder}/{fd}", os.O_RDONLY | os.O_NONBLOCK))
                    results[len(results)] = "opened"
                except OSError as exc:
                    results[len(results)] = errno.errorcode[exc.errno or 0]
            return process

        with mock.patch.object(gpg.subprocess, "Popen", side_effect=start):
            gpg.decrypt(gpg.encrypt(DATA, PASSWORD), PASSWORD)
        self.assertEqual(list(results.values()), ["ENXIO"] * 8)


class Failures(unittest.TestCase):
    def failing(self, error):
        with (
            mock.patch.object(gpg.subprocess, "Popen", side_effect=error),
            self.assertRaises(gpg.GpgError) as caught,
        ):
            gpg.decrypt(b"x", "pw")
        return caught.exception

    def test_gpg_missing(self):
        self.assertIn("not installed", str(self.failing(FileNotFoundError(2, "x"))))

    def stand_in(self, script):
        """Put a shell script in gpg's place."""
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as file:
            file.write("#!/bin/sh\n" + script)
        self.addCleanup(os.unlink, file.name)
        os.chmod(file.name, 0o700)
        patch = mock.patch.object(gpg, "GPG", file.name)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_stuck_gpg_is_stopped_and_leaks_no_partial_output(self):
        self.stand_in("echo FAKE-secret; exec sleep 30\n")
        started = time.monotonic()
        with (
            mock.patch.object(gpg, "TIMEOUT_SECONDS", 0.3),
            self.assertRaises(gpg.GpgError) as caught,
        ):
            gpg.decrypt(b"x", "pw")
        self.assertLess(time.monotonic() - started, 5)
        self.assertIn("too long", str(caught.exception))
        self.assertTrue(caught.exception.__suppress_context__)

    def test_gpg_giving_up_before_reading_everything(self):
        self.stand_in("echo '[GNUPG:] ERROR x 1_BAD_PASSPHRASE' >&2; exit 2\n")
        for size in (10, 5_000_000):
            with self.subTest(size=size), self.assertRaises(gpg.WrongPassword):
                gpg.decrypt(b"x" * size, "pw")

    def test_nothing_left_open(self):
        before = len(os.listdir("/proc/self/fd"))
        self.failing(FileNotFoundError(2, "x"))
        self.assertEqual(len(os.listdir("/proc/self/fd")), before)
        gpg.encrypt(b"x", "pw")
        self.assertEqual(len(os.listdir("/proc/self/fd")), before)
