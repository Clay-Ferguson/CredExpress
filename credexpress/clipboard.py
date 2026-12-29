"""Copying a secret so that it can be taken back.

An ordinary copy can't be. GNOME saves its own copy of any text the moment it is
put on the clipboard, and offers that again as soon as the app clears the
clipboard, quits or crashes. `QClipboard.clear()` therefore brings a password
*back*, and so does replacing it with empty text.

So the secret never leaves the app until something asks for it. `SecretText` is
asked on every paste, and decides then what to answer. Both rules below were tested
on GNOME Wayland, and simplifying either one brings the problem back.
"""

from __future__ import annotations

import math
import time

from PyQt6.QtCore import QByteArray, QMetaType, QMimeData, QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication

CLEAR_SECONDS = 20

# Refuse everyone for this long after copying, whatever has focus.
HOLD_SECONDS = 0.5

TEXT_FORMATS = ("text/plain;charset=utf-8", "text/plain")

# Asks clipboard history tools not to keep this. Some honor it.
HINT_FORMAT = "x-kde-passwordManagerHint"


def now() -> float:
    """Seconds on a clock that, unlike time.monotonic(), keeps counting while the
    computer sleeps. Otherwise closing the lid would stretch the 20 seconds."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class SecretText(QMimeData):
    """Clipboard contents that answer each paste request, and can stop answering."""

    def __init__(self, text: str, from_editor: bool = False) -> None:
        super().__init__()
        self._text = text
        # Kept separately for pasting back into the editor, which has to work for
        # longer: text that was cut and could no longer be pasted would be lost.
        self._inside = text if from_editor else ""
        self._copied = now()

    def seconds_left(self) -> float:
        return self._copied + CLEAR_SECONDS - now() if self._text else 0

    def withdraw(self) -> None:
        """Answer nothing from here on. Touches only our own copy of the text, never
        the clipboard, so it can't wipe something copied elsewhere since. It is safe
        to call after Qt has deleted the underlying object."""
        self._text = ""

    def inside_text(self) -> str:
        """The text for this app's own fields, which are refused like anyone else when
        they ask through the clipboard, because the app has focus then."""
        return self._inside or (self._text if self.seconds_left() > 0 else "")

    def leave_editor(self) -> None:
        self._inside = ""

    def _answer(self) -> str:
        if self.seconds_left() <= 0:
            return ""
        # A request made while this app has focus, or right after copying, is the
        # desktop saving its own copy. It gets nothing, so nothing is what it can
        # offer later. A real paste happens in another app, so focus has moved.
        if QApplication.focusWindow() is not None or now() - self._copied < HOLD_SECONDS:
            return ""
        return self._text

    # -- what Qt calls -----------------------------------------------------

    def formats(self) -> list[str]:
        return [*TEXT_FORMATS, HINT_FORMAT]

    def hasFormat(self, mimetype: str | None) -> bool:
        return mimetype in self.formats()

    def retrieveData(self, mimetype: str | None, preferred: QMetaType) -> object:
        if mimetype == HINT_FORMAT:
            # Not plain bytes, which Qt would pass on as an empty value.
            return QByteArray(b"secret")
        return self._answer() if mimetype in TEXT_FORMATS else None


class SecretClipboard(QObject):
    """Copies secrets, one at a time, and withdraws each after CLEAR_SECONDS."""

    # Whole seconds until the copied text is withdrawn; 0 once it has been.
    remaining = pyqtSignal(int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._data: SecretText | None = None
        # The timer only updates the countdown and drops the text. Whether a paste is
        # answered is decided by the clock at that moment, so a late timer (after the
        # computer has been asleep, say) can't let one through.
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._tick)
        # Copying in the editor doesn't go through copy(), so it is noticed here.
        QApplication.clipboard().dataChanged.connect(self._clipboard_changed)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.withdraw)

    def copy(self, text: str) -> None:
        """Copy `text`, withdrawing whatever was copied before and starting over."""
        data = SecretText(text)
        self._follow(data)
        QApplication.clipboard().setMimeData(data)

    def is_current(self, data: SecretText) -> bool:
        """Whether `data` is the most recent copy, whose time is being counted down."""
        return data is self._data

    def _clipboard_changed(self) -> None:
        data = QApplication.clipboard().mimeData()
        if isinstance(data, SecretText) and data is not self._data:
            self._follow(data)

    def _follow(self, data: SecretText) -> None:
        if self._data is not None:
            self._data.withdraw()
        self._data = data
        self._timer.start()
        self._tick()

    def withdraw(self) -> None:
        if self._data is None:
            return
        self._data.withdraw()
        self._data = None
        self._timer.stop()
        self.remaining.emit(0)

    def _tick(self) -> None:
        if self._data is None:
            return
        left = self._data.seconds_left()
        if left <= 0:
            self.withdraw()
        else:
            self.remaining.emit(math.ceil(left))
