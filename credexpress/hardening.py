"""Keeping what the app holds out of core dumps and away from other programs. No Qt."""

from __future__ import annotations

import ctypes
import os
import resource
from collections.abc import Iterator
from contextlib import contextmanager, suppress

PR_SET_DUMPABLE = 4
PTRACE_SCOPE = "/proc/sys/kernel/yama/ptrace_scope"


def disable_core_dumps() -> None:
    """A crash must not write the app's memory, or gpg's, to disk, passwords included.

    Not enough by itself. Where crashes go to a program, as on Ubuntu, Linux ignores
    the limit. For the app, what stops those is set_memory_readable(False), but gpg
    can't be protected that way.

    So the filter is emptied too, which leaves nearly all memory out of any dump. gpg
    inherits it. That covers a gpg that crashes by accident. It doesn't stop an attack,
    because any of the user's programs can set gpg's filter back and then crash it. What
    stops that is the package, which tells Ubuntu's crash reporter to ignore gpg.
    """
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    # A kernel built without core dumps doesn't have this file.
    with suppress(OSError), open("/proc/self/coredump_filter", "w", encoding="ascii") as handle:
        handle.write("0")


def leave_accessibility_service() -> None:
    """Keep the app's windows off the desktop's accessibility service. Call this before
    QApplication exists.

    Any of the user's programs can turn that service on and read the text in every
    window through it. That includes the editor, with every password in the file, so
    protecting the app's memory would mean little. The cost is that screen readers
    can't read the app either. Qt and GTK both take the service's address from this
    variable, and there is nothing at this one.
    """
    os.environ["AT_SPI_BUS_ADDRESS"] = "unix:path=/nonexistent/accessibility-off"


def set_memory_readable(readable: bool) -> None:
    """Whether the user's other programs may read this process's memory.

    Raises OSError if the kernel refuses.
    """
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_DUMPABLE, int(readable), 0, 0, 0) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def programs_can_attach() -> bool:
    """Whether Linux lets any of the user's programs attach to another, as a debugger
    does, and so read and change its memory.

    set_memory_readable(False) keeps them out of the app from then on. It can't protect
    gpg, or the app before that, and whoever got in earlier stays in.

    Ubuntu doesn't allow it, but some other systems do. Only root can change it. Without
    the file, the kernel has no such restriction. Anything unexpected counts as allowed,
    because a needless warning does less harm than a missing one.
    """
    try:
        with open(PTRACE_SCOPE, encoding="ascii") as handle:
            return int(handle.read()) < 1
    except (OSError, ValueError):
        return True


@contextmanager
def memory_readable() -> Iterator[None]:
    """Lift the protection for as long as Settings is open, and only then.

    The desktop portal provides the folder chooser, and it refuses requests from a
    process whose /proc entry it can't read. Only for use before any password has been
    typed: freed memory can still hold secrets long after the app has dropped them.
    """
    set_memory_readable(True)
    try:
        yield
    finally:
        set_memory_readable(False)
