"""The Edit screen: the whole file as text, with Find, Save and Cancel.

Every password is visible here, by design. It has a copy of the master password while it
is open, because saving needs it. Unsaved edits are locked away together with that copy.
"""

from __future__ import annotations

import hmac

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, messages, store
from .clipboard import SecretClipboard
from .editor import FindField, SecretEdit
from .gpg import GpgError
from .style import BUTTON_STYLE, PRIMARY_BUTTON_STYLE, button

Button = messages.Button


class EditPage(QWidget):
    # The editor is done with: the text now in the file, and what to say about it.
    finished = pyqtSignal(object, str)

    def __init__(self, clipboard: SecretClipboard, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = ""
        # The file as last loaded or saved, and None while the editor is closed.
        self._loaded: store.Loaded | None = None
        self._password = ""
        self._matches: list[tuple[int, int]] = []

        self._find = FindField(clipboard)
        self._find.textChanged.connect(self._search)
        self._find.next_wanted.connect(self._find_next)
        self._find.previous_wanted.connect(self._find_previous)
        self._count = QLabel()
        self._previous_button = button("Prev")
        self._previous_button.clicked.connect(self._find_previous)
        self._next_button = button("Next")
        self._next_button.clicked.connect(self._find_next)

        self._edit = SecretEdit(clipboard)
        self._find.left.connect(self._edit.setFocus)
        self._edit.textChanged.connect(self._changed)
        self._edit.cursorPositionChanged.connect(self._show_position)
        self._line = QLabel()
        self._copied = QLabel()
        clipboard.remaining.connect(self._show_remaining)
        # Marks are brought up to date shortly after typing stops, not at every key.
        self._refind = QTimer(self)
        self._refind.setSingleShot(True)
        self._refind.setInterval(150)
        self._refind.timeout.connect(self._mark_matches)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.setStyleSheet(BUTTON_STYLE)
        self._save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self._save_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self._cancel_button = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save_and_finish)
        buttons.rejected.connect(self._cancel)

        for keys, action in (
            (QKeySequence.StandardKey.Find, self._start_find),
            (QKeySequence.StandardKey.FindNext, self._find_next),
            (QKeySequence.StandardKey.FindPrevious, self._find_previous),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setKeys(keys)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)

        find_row = QHBoxLayout()
        find_row.setSpacing(10)
        find_row.addWidget(self._find, 1)
        find_row.addWidget(self._count)
        find_row.addWidget(self._previous_button)
        find_row.addWidget(self._next_button)
        button_row = QHBoxLayout()
        button_row.setSpacing(20)
        button_row.addWidget(self._line)
        button_row.addWidget(self._copied, 1)
        button_row.addWidget(buttons)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addLayout(find_row)
        layout.addWidget(self._edit, 1)
        layout.addLayout(button_row)
        self._search()

    # -- opening and closing -----------------------------------------------

    def open(self, path: str, loaded: store.Loaded, password: str) -> bool:
        """Start editing. False, with nothing kept, if the text can't be edited safely."""
        if not self._edit.load(loaded.text):
            self.close_editor()
            return False
        self._path, self._loaded, self._password = path, loaded, password
        self._changed()
        self._show_position()
        self._edit.setFocus()
        return True

    def close_editor(self) -> None:
        """Drop the text, the master password and the search. Asks nothing."""
        self._loaded = None
        self._password = ""
        self._find.setText("")
        self._refind.stop()
        self._edit.clear_all()

    def is_open(self) -> bool:
        return self._loaded is not None

    def has_changes(self) -> bool:
        return self._loaded is not None and self._edit.text() != self._loaded.text

    def settle(self) -> bool:
        """Before leaving: deal with unsaved changes. True once nothing would be lost
        that the user didn't choose to lose."""
        if not self.has_changes():
            return True
        answer = messages.question(
            self.window(),
            f"Unsaved changes — {APP_NAME}",
            "Save your changes to the credential file?",
            Button.Save | Button.Discard | Button.Cancel,
            Button.Save,
        )
        if answer == Button.Save:
            return self._save()
        # Anything else, such as the box being closed by the idle lock, means stay.
        return answer == Button.Discard

    def _save(self) -> bool:
        """Write the file. On failure, say why and leave everything as it is."""
        assert self._loaded is not None
        text = self._edit.text()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            raw = store.save(self._path, self._loaded.raw, text, self._password)
        except (GpgError, store.StoreError) as exc:
            failure = str(exc)
        else:
            self._loaded = store.Loaded(raw, text)
            return True
        finally:
            QApplication.restoreOverrideCursor()
        messages.critical(
            self.window(),
            f"Not saved — {APP_NAME}",
            f"{failure}\n\nThe credential file was not replaced, and your text is still in "
            "the editor.",
        )
        return False

    def _save_and_finish(self) -> None:
        if self._save():
            self._finish("Saved. The previous version is in the bak folder.")

    def _cancel(self) -> None:
        before = self._loaded
        if self.settle():
            saved = self._loaded is not before
            self._finish("Saved. The previous version is in the bak folder." if saved else "")

    def _finish(self, note: str) -> None:
        assert self._loaded is not None
        text = self._loaded.text
        self.close_editor()
        self.finished.emit(text, note)

    # -- locking -----------------------------------------------------------

    def put_away(self) -> None:
        """Hide the text while the app is locked. Nothing is lost."""
        self._refind.stop()
        self._edit.put_away()

    def bring_back(self) -> None:
        self._edit.bring_back()
        self._mark_matches()
        self._edit.setFocus()

    def password_matches(self, password: str) -> bool:
        return hmac.compare_digest(password.encode("utf-8"), self._password.encode("utf-8"))

    # -- finding -----------------------------------------------------------

    def _start_find(self) -> None:
        """Ctrl+F. Text selected in the editor, within one line, is what to find."""
        cursor = self._edit.textCursor()
        selected = cursor.selectedText()
        if self._edit.hasFocus() and selected and "\u2029" not in selected:
            self._find.setText(selected)
        self._find.setFocus()
        self._find.selectAll()

    def find_service(self, service: str, line: int) -> None:
        """Search for the entry that was selected in the list, as if typed in Find.

        Starting from its line finds that very entry, and not an earlier one with a
        similar name. If the file has changed since, it is still the nearest match.

        The focus goes to Find, because the match is selected in the text, where a stray
        key press would replace it.
        """
        self._edit.go_to_line(line)
        self._find.setText(service)
        self._find.setFocus()
        self._find.selectAll()

    def _mark_matches(self) -> None:
        self._matches = self._edit.find_all(self._find.text())
        self._edit.mark(self._matches)
        self._show_count()

    def _search(self) -> None:
        """The text to find changed: go to the first match from where the cursor is."""
        self._mark_matches()
        start = self._edit.textCursor().selectionStart()
        self._go_to(next((m for m in self._matches if m[0] >= start), None), wrap_to=0)

    def _find_next(self) -> None:
        self._mark_matches()
        end = self._edit.textCursor().selectionEnd()
        self._go_to(next((m for m in self._matches if m[0] >= end), None), wrap_to=0)

    def _find_previous(self) -> None:
        self._mark_matches()
        start = self._edit.textCursor().selectionStart()
        self._go_to(next((m for m in reversed(self._matches) if m[1] <= start), None), wrap_to=-1)

    def _go_to(self, match: tuple[int, int] | None, wrap_to: int) -> None:
        if match is None and self._matches:
            match = self._matches[wrap_to]
        if match is not None:
            self._edit.select(*match)
        self._show_count()

    def _show_count(self) -> None:
        found = len(self._matches)
        self._previous_button.setEnabled(found > 0)
        self._next_button.setEnabled(found > 0)
        if not self._find.text():
            self._count.setText("")
        elif not found:
            self._count.setText("Not found")
        else:
            cursor = self._edit.textCursor()
            here = (cursor.selectionStart(), cursor.selectionEnd())
            if here in self._matches:
                self._count.setText(f"{self._matches.index(here) + 1} of {found}")
            else:
                self._count.setText(f"{found} found")

    # -- status ------------------------------------------------------------

    def _changed(self) -> None:
        self._save_button.setEnabled(self.has_changes())
        if self._find.text():
            self._refind.start()

    def _show_position(self) -> None:
        self._line.setText(f"Line {self._edit.textCursor().blockNumber() + 1}")
        self._show_count()

    def _show_remaining(self, seconds: int) -> None:
        self._copied.setText(f"Copied text clears in {seconds} s." if seconds else "")
