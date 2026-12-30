"""Entry point: python -m credexpress [FILE.gpg]

The credential file comes from ~/.config/credexpress/credexpress-config.yaml, chosen in
the Settings dialog that opens on first run, or by naming it on the command line.
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from types import TracebackType

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication, QDialog

from . import APP_NAME, hardening, messages
from .config import ICON, Settings, load_settings, problem, use_file
from .main_window import MainWindow
from .settings_dialog import SettingsDialog


def ensure_settings() -> Settings | None:
    """Settings good enough to start with, or None to exit.

    Valid saved settings are used as they are. Anything else opens the Settings
    dialog first: a first run, a folder that has since disappeared, or a config
    file that won't parse. Cancelling it is how the user declines, and exits.
    """
    settings, error = load_settings()
    if error is None and problem(settings) is None:
        return settings
    dialog = SettingsDialog(settings, error)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.settings()


def describe(kind: type[BaseException], trace: TracebackType | None) -> str:
    """The type of an exception and where it came from, and nothing else.

    Never its message, and never a full traceback: a message can quote the data that
    caused the error, which here can be a password, and stderr can end up in the
    system journal on disk.
    """
    lines = [f"{kind.__module__}.{kind.__qualname__}"]
    for frame in traceback.extract_tb(trace):
        lines.append(f"  {os.path.basename(frame.filename)}, line {frame.lineno}")
    return "\n".join(lines)


def _print_error(text: str) -> None:
    if sys.__stderr__ is not None:
        sys.__stderr__.write(f"{APP_NAME} internal error: {text}\n")


def _forget_exception() -> None:
    """Drop the copy of an unhandled exception that Python keeps for debuggers.

    Python sets these just before it calls the exception hook. They hold on to every
    variable of the functions that failed until the next such exception, so after an
    error while unlocking or saving, the master password and the decrypted text would
    still be there after locking.
    """
    # Set, not deleted, because Python 3.11 has no last_exc.
    for name in ("last_type", "last_value", "last_traceback", "last_exc"):
        setattr(sys, name, None)


def _report_unhandled(
    kind: type[BaseException], value: BaseException, trace: TracebackType | None
) -> None:
    """Show an exception that escaped a slot, instead of dying of it.

    PyQt6 aborts the whole process when a Python exception leaves a slot and no
    `sys.excepthook` has been installed, which would lose unsaved edits.

    Nothing may escape from here. If something does, Python prints the original
    exception itself, with its message.
    """
    _forget_exception()
    text = describe(kind, trace)
    _print_error(text)
    if QApplication.instance() is not None:
        try:
            messages.critical(
                None,
                f"{APP_NAME} — internal error",
                f"Something went wrong inside {APP_NAME}.\n\n{text}",
            )
        except Exception as exc:
            _print_error(describe(type(exc), exc.__traceback__))


def _report_unraisable(unraisable: object) -> None:
    """The same, without the dialog, for exceptions Python can only print. Its own
    version prints the message too."""
    kind = getattr(unraisable, "exc_type", None) or Exception
    _print_error(describe(kind, getattr(unraisable, "exc_traceback", None)))


def read_command_line() -> None:
    """Save a credential file named on the command line as the one to use from now on.

    Done before anything else reads the config, so the rest of the app never knows
    where the setting came from. Exits, with the config unchanged, if the file can't be
    used, and also for --help and for anything unexpected.
    """
    parser = argparse.ArgumentParser(
        prog="credexpress", description="Look up and copy passwords from an encrypted file."
    )
    parser.add_argument(
        "file",
        nargs="?",
        metavar="FILE.gpg",
        help="switch to this credential file, now and for every later start",
    )
    path = parser.parse_args().file
    if path is not None:
        issue = use_file(path)
        if issue:
            parser.error(f"{path!r}: {issue}")


def main() -> int:
    hardening.disable_core_dumps()
    hardening.leave_accessibility_service()
    sys.excepthook = _report_unhandled
    sys.unraisablehook = _report_unraisable
    read_command_line()

    # Ties the window to credexpress.desktop, so the desktop shows our icon in the dock
    # and alt-tab instead of a generic one. Set before QApplication exists, because Qt
    # gives the desktop portal this name once, on starting.
    QApplication.setDesktopFileName("credexpress")
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    # applicationDisplayName is deliberately NOT set: Qt appends it to every window
    # title that isn't exactly it. Each window spells out its own full title.
    # The window's own icon. An installed copy also gets its dock icon from the themed
    # icons the .deb installs; a checkout run has only this.
    if os.path.isfile(ICON):
        app.setWindowIcon(QIcon(ICON))

    settings = ensure_settings()
    if settings is None:
        return 0

    # After startup Settings, because its folder chooser needs the memory readable,
    # and before the first password prompt. If the kernel refuses, don't start.
    hardening.set_memory_readable(False)
    window = MainWindow(settings)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
