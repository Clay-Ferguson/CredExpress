"""Tests, run by ./test.sh. Fake data only.

Importing this package points everything the app reads from its surroundings at a
temporary folder, before any test module can import the app: the home folder (so
the real config is never touched), gpg's own folder, and the folder for the lock.
"""

import atexit
import faulthandler
import os
import subprocess
import tempfile

# A dialog nobody answers would wait for ever. This prints where it is and gives up.
faulthandler.dump_traceback_later(60, exit=True)

_root = tempfile.TemporaryDirectory(prefix="credexpress-test-")


def _folder(name: str) -> str:
    path = os.path.join(_root.name, name)
    os.mkdir(path, 0o700)
    return path


os.environ["HOME"] = _folder("home")
os.environ["GNUPGHOME"] = _folder("gnupg")
os.environ["XDG_RUNTIME_DIR"] = _folder("run")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ.pop("XDG_CONFIG_HOME", None)


def _clean_up() -> None:
    # The app's own calls never start a gpg-agent, but a plain `gpg -c` does. This
    # reaches only the one belonging to the temporary GNUPGHOME.
    subprocess.run(["gpgconf", "--kill", "gpg-agent"], capture_output=True, timeout=10)
    _root.cleanup()


atexit.register(_clean_up)
