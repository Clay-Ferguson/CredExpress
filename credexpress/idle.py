"""Noticing that nobody has used the app for a while."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QInputMethodEvent
from PyQt6.QtWidgets import QApplication

from .clipboard import now

IDLE_SECONDS = 5 * 60

INPUT_EVENTS = frozenset(
    (
        QEvent.Type.KeyPress,
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseMove,
        QEvent.Type.Wheel,
        QEvent.Type.TouchBegin,
        QEvent.Type.TouchUpdate,
    )
)


class IdleWatch(QObject):
    """Emits `idle` after IDLE_SECONDS without keyboard or mouse input to the app."""

    idle = pyqtSignal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._last = now()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._check)
        self._timer.start()
        app = QApplication.instance()
        assert app is not None
        app.installEventFilter(self)

    def _check(self) -> bool:
        """Emit `idle` if it is time, and say whether it was.

        The clock keeps counting while the computer sleeps (see `clipboard.now()`), so
        time spent asleep is time spent idle.
        """
        if now() - self._last < IDLE_SECONDS:
            return False
        # Restarted first, because handling the signal can bring more events here.
        self._last = now()
        self.idle.emit()
        return True

    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:
        if event is None:
            return False
        kind = event.type()
        # Typing through an input method (ibus, on GNOME) arrives as this and not as
        # key presses. It also sends empty ones when focus moves, which aren't input.
        typed = (
            kind == QEvent.Type.InputMethod
            and isinstance(event, QInputMethodEvent)
            and bool(event.commitString() or event.preeditString())
        )
        if not typed and kind not in INPUT_EVENTS:
            return False
        # The time is checked before this counts as activity. Otherwise the key press
        # that wakes the computer would restart the clock before the timer noticed. That
        # event is swallowed: it was meant for a screen that is now locked.
        if self._check():
            return True
        self._last = now()
        return False
