"""The Search screen: find an entry by service name, and copy from it.

Passwords are never shown, and are never given to a widget: the list holds only the
service and username, and a row's position leads back to its entry.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject, Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent, QPalette
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from windowchrome import apply_scrollbars

from . import UI_POINT_SIZE
from .clipboard import SecretClipboard
from .entries import Entry, Parsed, matching
from .style import SCROLLBAR_HANDLE, button, field_background, field_style

# These move through the list even while the search field has focus.
LIST_KEYS = (Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown)

IDLE_STATUS = "Enter copies the selected password."


def _line_numbers(lines: tuple[int, ...]) -> str:
    """"Line 4", "Lines 4 and 9" or "Lines 4, 9 and 12"."""
    if len(lines) == 1:
        return f"Line {lines[0]}"
    return f"Lines {', '.join(map(str, lines[:-1]))} and {lines[-1]}"


class SearchPage(QWidget):
    edit_requested = pyqtSignal()
    lock_requested = pyqtSignal()

    def __init__(self, clipboard: SecretClipboard, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._clipboard = clipboard
        self._clipboard.remaining.connect(self._show_remaining)
        self._entries: tuple[Entry, ...] = ()
        # The entries in the list, in the same order as its rows.
        self._shown: list[Entry] = []
        # What the status line says was copied, such as "Password for My Bank".
        self._copied = ""

        self._search = QLineEdit()
        self._search.setAccessibleName("Search by service name")
        self._search.setPlaceholderText("Search by service name")
        self._search.setClearButtonEnabled(True)
        self._search.setStyleSheet(field_style("QLineEdit"))
        self._search.textChanged.connect(self._filter)
        self._search.returnPressed.connect(self._copy_password)
        self._search.installEventFilter(self)

        self._list = QTreeWidget()
        self._list.setAccessibleName("Entries")
        self._list.setHeaderLabels(["Service", "Username"])
        self._list.setRootIsDecorated(False)
        self._list.setUniformRowHeights(True)
        self._list.setAllColumnsShowFocus(True)
        self._list.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._list.header().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._list.header().setSectionsClickable(False)
        self._list.header().setStyleSheet(
            f"QHeaderView::section {{ font-size: {UI_POINT_SIZE}pt; padding: 4px 6px; }}"
        )
        self._list.setStyleSheet(field_style("QTreeWidget"))
        apply_scrollbars(self._list, field_background(), SCROLLBAR_HANDLE)
        self._list.currentItemChanged.connect(self._update_buttons)
        # Enter while the list has focus, and a double click.
        self._list.itemActivated.connect(self._copy_password)

        self._problems = QLabel()
        self._problems.setWordWrap(True)
        self._status = QLabel()
        self._status.setTextFormat(Qt.TextFormat.PlainText)
        self._status.setWordWrap(True)

        self._username_button = button("Copy username")
        self._username_button.clicked.connect(self._copy_username)
        self._password_button = button("Copy password")
        self._password_button.clicked.connect(self._copy_password)
        self._edit_button = button("Edit")
        self._edit_button.clicked.connect(self.edit_requested)
        self._lock_button = button("Lock")
        self._lock_button.clicked.connect(self.lock_requested)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addWidget(self._username_button)
        buttons.addWidget(self._password_button)
        buttons.addStretch(1)
        buttons.addWidget(self._edit_button)
        buttons.addWidget(self._lock_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self._search)
        layout.addWidget(self._list, 1)
        layout.addWidget(self._problems)
        layout.addWidget(self._status)
        layout.addLayout(buttons)
        self.clear()

    # -- contents ----------------------------------------------------------

    def load(self, parsed: Parsed) -> None:
        self._entries = parsed.entries
        self._copied = ""
        self._problems.setVisible(bool(parsed.malformed))
        if parsed.malformed:
            # Numbers only. The line itself may well contain a password.
            self._problems.setText(
                f"{_line_numbers(parsed.malformed)} couldn't be read. An entry needs a "
                "service, a username and a password, separated by commas."
            )
        self._search.setText("")
        self._filter()
        self._status.setText(IDLE_STATUS if parsed.entries else "There are no entries yet.")
        self._search.setFocus()

    def clear(self) -> None:
        """Drop every entry. What was copied stays pasteable until its time is up."""
        self.load(Parsed((), ()))

    def show_status(self, text: str) -> None:
        self._status.setText(text)

    def _filter(self) -> None:
        self._shown = matching(self._entries, self._search.text())
        faint = self._list.palette().brush(QPalette.ColorRole.PlaceholderText)
        self._list.clear()
        for entry in self._shown:
            item = QTreeWidgetItem([entry.name, entry.username or "none"])
            if not entry.username:
                item.setForeground(1, faint)
            self._list.addTopLevelItem(item)
        if self._shown:
            self._list.setCurrentItem(self._list.topLevelItem(0))
        self._update_buttons()

    def _selected(self) -> Entry | None:
        row = self._list.indexOfTopLevelItem(self._list.currentItem())
        return self._shown[row] if 0 <= row < len(self._shown) else None

    def _update_buttons(self) -> None:
        entry = self._selected()
        self._password_button.setEnabled(entry is not None)
        self._username_button.setEnabled(entry is not None and bool(entry.username))

    # -- copying -----------------------------------------------------------

    def _copy_username(self) -> None:
        entry = self._selected()
        if entry is not None and entry.username:
            self._copy(entry.username, f"Username for {entry.name}")

    def _copy_password(self) -> None:
        entry = self._selected()
        if entry is not None:
            self._copy(entry.password, f"Password for {entry.name}")

    def _copy(self, text: str, what: str) -> None:
        self._copied = what
        self._clipboard.copy(text)

    def _show_remaining(self, seconds: int) -> None:
        if not self._copied:
            return
        if seconds:
            self._status.setText(f"{self._copied} copied. Clears in {seconds} s.")
        else:
            self._status.setText(f"{self._copied} cleared from the clipboard.")
            self._copied = ""

    # -- keyboard ----------------------------------------------------------

    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:
        if (
            watched is self._search
            and isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and event.key() in LIST_KEYS
        ):
            QApplication.sendEvent(self._list, event)
            return True
        return super().eventFilter(watched, event)
