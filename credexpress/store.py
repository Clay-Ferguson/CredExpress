"""The encrypted file: loading, creating and saving it. No Qt.

Decrypted text exists only as the values these functions take and return. Every
file written here is already encrypted, including temporary ones and backups.

`path` is always the credential file, as an absolute path that `config.problem()` has
nothing to say about.
"""

from __future__ import annotations

import fcntl
import os
import tempfile
import time
from dataclasses import dataclass, field

from . import gpg
from .config import EXTENSION

BACKUP_DIR = "bak"
LOCK_NAME = "credexpress-edit.lock"

STARTER_TEXT = """\
# CredExpress credentials
#
# One entry per line, starting with ">" as the very first character:
#
#   >Service Name, username, password
#
# The first two commas separate the three parts, so a password may contain
# commas. Nothing needs quoting or escaping: what is written is what is copied.
# Leave the username empty if there isn't one. Lines that don't start with ">",
# like these, are ignored by search.

# Example (remove the first two characters to turn it into an entry):
# >Example Service, my-username, my-password
"""


class StoreError(Exception):
    """The file could not be read or written. The message is safe to show."""


class ChangedOnDisk(StoreError):
    """Something else changed the file after it was loaded."""


class AlreadyExists(StoreError):
    """There is a credential file already, so a new one was not created."""


class EditorBusy(StoreError):
    """Another copy of the app is editing."""


@dataclass(frozen=True, slots=True)
class Loaded:
    """The file as it was on disk, and its text. Neither shows up if printed."""

    raw: bytes = field(repr=False)
    text: str = field(repr=False)


def has_creds(path: str) -> bool:
    """Whether there is a credential file. A dangling symlink counts: it is not
    a sign that a new file should be created over it."""
    return os.path.lexists(path)


def plain_file(path: str) -> str | None:
    """The path of an unencrypted copy left beside the file, if any: `creds.md` beside
    `creds.md.gpg`, which is what `gpg -c` leaves behind.

    Only its name is looked at. It is never opened."""
    plain = path.removesuffix(EXTENSION)
    # A folder can have that name too, such as `work` beside `work.gpg`.
    return plain if os.path.lexists(plain) and not os.path.isdir(plain) else None


def _read(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read()
    except OSError as exc:
        raise StoreError(f"{path} could not be read: {exc.strerror}.") from None


def _decode(data: bytes) -> str:
    """`data` as text, with CRLF and lone CR line endings made LF.

    That is the only change ever made to the text. Anything that isn't valid UTF-8
    is refused rather than patched up, because patching could alter a password.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        # `from None`: the original exception holds the whole decrypted file.
        raise StoreError("The decrypted file isn't valid UTF-8 text.") from None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def load(path: str, password: str) -> Loaded:
    """Decrypt the credential file. Raises StoreError or gpg.GpgError."""
    raw = _read(path)
    return Loaded(raw, _decode(gpg.decrypt(raw, password)))


def _encrypt_checked(text: str, password: str) -> bytes:
    """`text` encrypted, once it is certain that it decrypts to the same text."""
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError:
        raise StoreError("The text contains a character that can't be saved.") from None
    encrypted = gpg.encrypt(data, password)
    if gpg.decrypt(encrypted, password) != data:
        raise StoreError("The encrypted text did not decrypt back to the same text.")
    return encrypted


def _write_new(path: str, data: bytes) -> None:
    """Write `data` to `path`, which must not exist yet, and make sure it is on disk.

    Raises FileExistsError, leaving that file alone, if it does exist."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except BaseException:
        _remove(path)
        raise


def _remove(path: str) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


def _sync_dir(path: str) -> None:
    """Make a rename or a new file in `path` survive a power cut."""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _try_sync_dir(path: str) -> None:
    """The same, once the file is safely in place: a file system that can't sync a
    folder is then no reason to say that saving failed."""
    try:
        _sync_dir(path)
    except OSError:
        pass


def create(path: str, password: str) -> None:
    """Write a new encrypted file holding only comments that explain the format."""
    encrypted = _encrypt_checked(STARTER_TEXT, password)
    try:
        _write_new(path, encrypted)
    except FileExistsError:
        raise AlreadyExists(f"{path} already exists.") from None
    except OSError as exc:
        raise StoreError(f"{path} could not be created: {exc.strerror}.") from None
    _try_sync_dir(os.path.dirname(path))


def _back_up(path: str, raw: bytes) -> None:
    """Keep `raw`, the file as it is now, under a name nothing else has."""
    parent, name = os.path.split(path)
    folder = os.path.join(parent, BACKUP_DIR)
    try:
        os.mkdir(folder, 0o700)
    except FileExistsError:
        pass
    base = os.path.join(folder, f"{name}-{int(time.time())}")
    backup, extra = base, 1
    while True:
        try:
            _write_new(backup, raw)
            break
        except FileExistsError:
            extra += 1
            backup = f"{base}-{extra}"
    _sync_dir(folder)


def save(path: str, loaded_raw: bytes, text: str, password: str) -> bytes:
    """Replace the credential file with `text`, and return the new file's bytes.

    `loaded_raw` is the file as it was when the text was loaded. The order matters:
    nothing on disk is touched until the new contents are known to
    decrypt correctly, and the real file is replaced only once the old one is
    backed up. A failure at any point leaves the original as it was.

    Raises StoreError or gpg.GpgError.
    """
    # The link survives if the file is a symlink, and its target is replaced. The
    # temp file has to be beside that target: a rename can't cross file systems.
    target = os.path.realpath(path)
    folder = os.path.dirname(target)
    changed = ChangedOnDisk(f"{target} was changed by something else after it was opened.")

    if _read(target) != loaded_raw:
        raise changed
    encrypted = _encrypt_checked(text, password)

    temp = None
    try:
        # mkstemp creates the file with mode 0600.
        fd, temp = tempfile.mkstemp(dir=folder, prefix=".credexpress-", suffix=".tmp")
        with os.fdopen(fd, "wb") as handle:
            handle.write(encrypted)
            handle.flush()
            os.fsync(handle.fileno())
        _back_up(path, loaded_raw)
        # Checked again, because encrypting takes long enough for a sync program
        # to have replaced the file, and that version is in no backup.
        if _read(target) != loaded_raw:
            raise changed
        os.replace(temp, target)
        temp = None
    except OSError as exc:
        raise StoreError(f"The file was not saved: {exc.strerror}.") from None
    finally:
        if temp is not None:
            _remove(temp)

    _try_sync_dir(folder)
    return encrypted


class EditLock:
    """Lets only one editor be open at a time, across every running copy of the app.

    The kernel drops the lock when the process ends, however it ends, so a crash
    can't leave it stuck. The file itself is empty and is left in place: removing
    it would let two copies lock two different files of the same name.
    """

    def __init__(self) -> None:
        self._fd: int | None = None

    def acquire(self) -> None:
        """Take the lock, or raise EditorBusy."""
        if self._fd is not None:
            return
        folder = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        path = os.path.join(folder, LOCK_NAME)
        try:
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except OSError as exc:
            raise StoreError(f"{path} could not be opened: {exc.strerror}.") from None
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise EditorBusy("The credentials are being edited in another window.") from None
        except OSError as exc:
            os.close(fd)
            raise StoreError(f"{path} could not be locked: {exc.strerror}.") from None
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
