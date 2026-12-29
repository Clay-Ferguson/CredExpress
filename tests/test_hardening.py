import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from credexpress import hardening

# In a process of its own, since both protections apply to the whole process.
CODE = """
import os, resource, subprocess
from credexpress import hardening
owner = lambda: os.stat("/proc/self/environ").st_uid
hardening.disable_core_dumps()
print(resource.getrlimit(resource.RLIMIT_CORE))
# Read by another program, because what matters is that gpg inherits it.
print(int(subprocess.check_output(["cat", "/proc/self/coredump_filter"]), 16))
hardening.set_memory_readable(False)
print(owner() == os.getuid())
with hardening.memory_readable():
    print(owner() == os.getuid())
print(owner() == os.getuid())
# gpg still has to work from a protected process.
from credexpress import gpg
print(gpg.decrypt(gpg.encrypt(b"x", "pw"), "pw"))
input()
"""


class Hardening(unittest.TestCase):
    def test_memory_is_private_and_nothing_dumps_core(self):
        with subprocess.Popen(
            [sys.executable, "-c", CODE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as child:
            assert child.stdin is not None and child.stdout is not None
            lines = [child.stdout.readline().strip() for _ in range(6)]
            try:
                self.assertEqual(lines, ["(0, 0)", "0", "False", "True", "False", "b'x'"])
                # As another of the user's programs would try it.
                for name in ("environ", "mem"):
                    with self.subTest(name), self.assertRaises(PermissionError):
                        open(f"/proc/{child.pid}/{name}", "rb").close()
            finally:
                child.stdin.write("\n")
                child.stdin.close()

    def test_whether_other_programs_can_attach(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "ptrace_scope")
            with mock.patch.object(hardening, "PTRACE_SCOPE", path):
                # No such file: the kernel has no restriction at all.
                self.assertTrue(hardening.programs_can_attach())
                for value, allowed in (("0", True), ("1", False), ("2", False), ("", True)):
                    with self.subTest(value):
                        with open(path, "w", encoding="ascii") as handle:
                            handle.write(f"{value}\n")
                        self.assertIs(hardening.programs_can_attach(), allowed)
