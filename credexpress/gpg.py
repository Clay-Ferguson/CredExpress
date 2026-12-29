"""Encrypting and decrypting, all of it done by the `gpg` program.

Deliberately Qt-free, so it can be tested without a display.

Nothing here writes a file. The data goes through stdin and stdout, and the
master password through a channel of its own, so neither ever appears on a command
line (which any program can read), in the environment, or on disk.

All of those channels are sockets, and must not be turned back into pipes. Any
program of the same user can open another program's pipes, as /proc/<pid>/fd/<n>,
and take what is in them. The app is protected against that, but gpg can't be. Tried
with pipes, a small script got the master password at every unlock. Linux doesn't
let sockets be opened that way.

The errors raised here are safe to show: they are fixed sentences, never text
taken from gpg's output or from the data.
"""

from __future__ import annotations

import selectors
import socket
import subprocess
import time

GPG = "/usr/bin/gpg"

# --no-options       ignore the user's gpg.conf, so results are predictable
# --no-keyring       password encryption uses no keys, but without this gpg fails when
#                    there is no ~/.gnupg, and --no-options stops it making one
# --no-symkey-cache  without it, gpg can hand the master password to gpg-agent,
#                    which remembers it after this app has closed
# --pinentry-mode loopback, --batch
#                    never put up a password popup of gpg's own
BASE_ARGS = (
    "--no-options",
    "--no-keyring",
    "--batch",
    "--quiet",
    "--no-symkey-cache",
    "--pinentry-mode",
    "loopback",
    "--status-fd",
    "2",
)

DECRYPT_ARGS = ("--decrypt", "--output", "-")

# The highest count gpg accepts, so each guess at the password costs as much as
# possible. Always give one: without it (or with 1024 or less) gpg starts
# gpg-agent just to be told what count to use.
S2K_COUNT = 65011712

STATUS_PREFIX = "[GNUPG:] "

# Far beyond any real password. The limit is there because the whole password is
# sent before gpg starts reading, which would block for ever if it didn't fit in the
# socket's buffer.
MAX_PASSWORD_BYTES = 4096

# gpg takes well under a second. This only keeps a stuck one from hanging the app.
TIMEOUT_SECONDS = 60


class GpgError(Exception):
    """gpg could not do what was asked. The message is safe to show."""


class BadPassword(GpgError):
    """The master password is one gpg can't be given at all."""


class WrongPassword(GpgError):
    """The master password doesn't open this file."""


class DamagedFile(GpgError):
    """The file is encrypted, but has been altered or cut short."""


class NotEncrypted(GpgError):
    """The file isn't an encrypted file."""


def password_problem(password: str) -> str | None:
    """Why `password` can't be a master password, or None if it can."""
    if not password:
        return "Enter the master password."
    # gpg reads the password up to the first newline, so one containing a newline
    # would silently be cut short.
    if any(char in password for char in "\n\r\0"):
        return "The master password can't contain a line break."
    try:
        encoded = password.encode("utf-8")
    except UnicodeEncodeError:
        return "The master password contains a character that can't be used."
    if len(encoded) > MAX_PASSWORD_BYTES:
        return "The master password is too long."
    return None


def _exchange(
    data: bytes,
    stdin: socket.socket,
    stdout: socket.socket,
    stderr: socket.socket,
    deadline: float,
) -> tuple[bytes, bytes]:
    """Send gpg `data` and collect everything it writes to stdout and stderr.

    Both at once, because gpg starts writing before it has read everything, and stops
    reading when nobody takes what it writes. Raises TimeoutError at the deadline.
    """
    unsent = memoryview(data)
    received = {stdout: bytearray(), stderr: bytearray()}
    with selectors.DefaultSelector() as waiting:
        waiting.register(stdin, selectors.EVENT_WRITE)
        for sock in (stdin, stdout, stderr):
            sock.setblocking(False)
        for sock in received:
            waiting.register(sock, selectors.EVENT_READ)
        while waiting.get_map():
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError
            ready = [key.fileobj for key, _ in waiting.select(left)]
            for sock, chunks in received.items():
                if sock in ready:
                    chunk = sock.recv(65536)
                    chunks += chunk
                    if not chunk:
                        waiting.unregister(sock)
            if stdin in ready:
                try:
                    unsent = unsent[stdin.send(unsent) :]
                except (BrokenPipeError, ConnectionResetError):
                    # gpg gave up without reading it all. Its status lines say why.
                    unsent = unsent[:0]
                if not unsent:
                    waiting.unregister(stdin)
                    stdin.close()
    return bytes(received[stdout]), bytes(received[stderr])


def _run(args: tuple[str, ...], data: bytes, password: str) -> tuple[int, bytes, list[str]]:
    """Run gpg on `data`: its exit code, its output, and its status lines."""
    issue = password_problem(password)
    if issue:
        raise BadPassword(issue)

    # One end of each is the app's and the other gpg's.
    channels = [socket.socketpair() for _ in range(4)]
    (secret, gpg_secret), (stdin, gpg_stdin), (stdout, gpg_stdout), (stderr, gpg_stderr) = channels
    try:
        secret.sendall(password.encode("utf-8") + b"\n")
        secret.close()
        # `from None` on all of these: the original has no business travelling further.
        try:
            process = subprocess.Popen(
                [GPG, *BASE_ARGS, "--passphrase-fd", str(gpg_secret.fileno()), *args],
                stdin=gpg_stdin.fileno(),
                stdout=gpg_stdout.fileno(),
                stderr=gpg_stderr.fileno(),
                pass_fds=(gpg_secret.fileno(),),
            )
        except FileNotFoundError:
            raise GpgError(f"{GPG} is not installed.") from None
        except OSError as exc:
            raise GpgError(f"{GPG} could not be run: {exc.strerror}.") from None
        with process:
            try:
                # Otherwise the app would never see that gpg had closed its ends.
                for _, theirs in channels:
                    theirs.close()
                deadline = time.monotonic() + TIMEOUT_SECONDS
                output, messages = _exchange(data, stdin, stdout, stderr, deadline)
                code = process.wait(max(0.1, deadline - time.monotonic()))
            except (TimeoutError, subprocess.TimeoutExpired):
                raise GpgError("gpg took too long and was stopped.") from None
            finally:
                # Does nothing if it has finished.
                process.kill()
    finally:
        for pair in channels:
            for end in pair:
                end.close()

    lines = messages.decode("utf-8", "replace").splitlines()
    status = [line[len(STATUS_PREFIX) :] for line in lines if line.startswith(STATUS_PREFIX)]
    return code, output, status


def decrypt(data: bytes, password: str) -> bytes:
    """The decrypted contents of `data`.

    Success needs both a zero exit code and DECRYPTION_OKAY. gpg exits with zero
    for a file that was only ever packed and never encrypted, and it writes the
    decrypted text of an altered file to stdout *before* noticing and failing, so
    neither the exit code nor having some output is enough.
    """
    code, output, status = _run(DECRYPT_ARGS, data, password)
    if code == 0 and "DECRYPTION_OKAY" in status:
        return output
    if any(line.startswith("ERROR ") and line.endswith("_BAD_PASSPHRASE") for line in status):
        raise WrongPassword("Wrong master password.")
    # BEGIN_DECRYPTION appears whenever there was something encrypted to work on.
    # A file cut short reports no BADMDC, only that decryption failed.
    if "BEGIN_DECRYPTION" in status:
        raise DamagedFile("The file is damaged, or has been altered since it was saved.")
    raise NotEncrypted("The file isn't a password-encrypted GPG file.")


def encrypt(data: bytes, password: str) -> bytes:
    """`data`, encrypted so that a plain `gpg -d` can open it."""
    args = (
        "--cipher-algo",
        "AES256",
        "--s2k-mode",
        "3",
        "--s2k-digest-algo",
        "SHA512",
        "--s2k-count",
        str(S2K_COUNT),
        "--symmetric",
        "--output",
        "-",
    )
    code, output, _ = _run(args, data, password)
    if code != 0 or not output:
        raise GpgError("gpg could not encrypt the text.")
    return output
