"""Shared by the test modules."""

import os
import tempfile
import unittest
from unittest import mock

from credexpress import gpg

PASSWORD = "fake master pässword \"quoted\" back\\slash"
SECRET = "FAKE-s3cret, with \"quotes\" \\ and\u00a0nbsp"
TEXT = f"""# Section
>Example Bank, alice, {SECRET}
>Mail, , mail-password
>GitHub, bob@example.com, gh-pass
not an entry
>broken, only one comma
>Empty, carol,
"""


class FastGpg(unittest.TestCase):
    """Uses a low hash count, so gpg takes milliseconds. test_gpg.py checks the real
    one. It must be over 1024: at or below that, gpg starts gpg-agent to ask for one."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.object(gpg, "S2K_COUNT", 65536)
        patch.start()
        self.addCleanup(patch.stop)


class WithDataDir(FastGpg):
    """`self.path` is a credential file in the new folder `self.dir`. It holds TEXT,
    encrypted with PASSWORD."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(prefix="credexpress-data-")
        self.addCleanup(folder.cleanup)
        self.dir = folder.name
        self.path = os.path.join(self.dir, "creds.md.gpg")
        self.write(TEXT)

    def write(self, text, password=PASSWORD):
        with open(self.path, "wb") as handle:
            handle.write(gpg.encrypt(text.encode("utf-8"), password))

    def raw(self):
        with open(self.path, "rb") as handle:
            return handle.read()

    def names(self):
        """Every file in the data folder, by relative path."""
        return sorted(
            os.path.relpath(os.path.join(folder, name), self.dir)
            for folder, _, files in os.walk(self.dir)
            for name in files
        )
