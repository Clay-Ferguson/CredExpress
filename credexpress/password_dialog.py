"""Fields and dialogs for typing the master password."""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)
from windowchrome import apply_frame

from . import APP_NAME, UI_POINT_SIZE, input_method, store
from .gpg import GpgError, password_problem
from .style import BUTTON_STYLE, field_style

MIN_WIDTH = 520


class _PasswordField(QLineEdit):
    def inputMethodQuery(self, query: Qt.InputMethodQuery) -> Any:
        if query in input_method.HIDDEN:
            return input_method.HIDDEN[query]
        return super().inputMethodQuery(query)


def password_field(name: str) -> QLineEdit:
    """A field that shows dots. `name` is what a screen reader calls it."""
    field = _PasswordField()
    field.setAccessibleName(name)
    field.setEchoMode(QLineEdit.EchoMode.Password)
    # So that input methods neither learn from it nor suggest anything.
    field.setInputMethodHints(field.inputMethodHints() | input_method.SENSITIVE)
    field.setStyleSheet(field_style("QLineEdit"))
    return field


def take_text(field: QLineEdit) -> str:
    """What was typed, emptying the field. setText() and not clear(), because clear()
    keeps the old text in the field's undo history."""
    text = field.text()
    field.setText("")
    return text


class NewPasswordDialog(QDialog):
    """Asks for a new master password twice."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"New master password — {APP_NAME}")
        self.setMinimumWidth(MIN_WIDTH)
        font = self.font()
        font.setPointSize(UI_POINT_SIZE)
        self.setFont(font)

        self._password = ""
        note = QLabel(
            "This password encrypts your credential file. It can't be recovered: if you "
            "forget it, nothing can open the file."
        )
        note.setWordWrap(True)
        self._first = password_field("New master password")
        self._second = password_field("Repeat the new master password")
        self._hint = QLabel()
        self._hint.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.setStyleSheet(BUTTON_STYLE)
        create = buttons.addButton("Create", QDialogButtonBox.ButtonRole.AcceptRole)
        assert create is not None
        self._create = create
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)
        layout.addWidget(note)
        layout.addWidget(QLabel("New master password:"))
        layout.addWidget(self._first)
        layout.addWidget(QLabel("Type it again:"))
        layout.addWidget(self._second)
        layout.addWidget(self._hint)
        layout.addStretch(1)
        layout.addWidget(buttons)
        # Only now that the button is inside the dialog. Any earlier and Qt forgets it, and
        # makes the first button the default instead, which on GNOME is Cancel.
        self._create.setDefault(True)

        self._first.textChanged.connect(self._validate)
        self._second.textChanged.connect(self._validate)
        self._validate()
        apply_frame(self)

    def _validate(self) -> None:
        first, second = self._first.text(), self._second.text()
        issue = password_problem(first) if first else None
        if issue is None and second and first != second:
            issue = "The two passwords don't match."
        self._hint.setText(issue or "")
        self._create.setEnabled(bool(first) and issue is None and first == second)

    def _accept(self) -> None:
        self._password = self._first.text()
        self.accept()

    def done(self, result: int) -> None:
        """Every way of closing the dialog comes through here."""
        self._first.setText("")
        self._second.setText("")
        super().done(result)

    def take_password(self) -> str:
        """The password, once. The dialog keeps no copy."""
        password, self._password = self._password, ""
        return password


class OpenEditorDialog(QDialog):
    """Asks for the master password again and decrypts the file afresh for editing.
    Accepted only once that has worked."""

    def __init__(self, data_dir: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Edit credentials — {APP_NAME}")
        self.setMinimumWidth(MIN_WIDTH)
        font = self.font()
        font.setPointSize(UI_POINT_SIZE)
        self.setFont(font)

        self._data_dir = data_dir
        self._opened: tuple[store.Loaded, str] | None = None
        note = QLabel(
            "The editor shows every password in the file. Enter the master password to open it:"
        )
        note.setWordWrap(True)
        self._field = password_field("Master password")
        self._message = QLabel()
        self._message.setTextFormat(Qt.TextFormat.PlainText)
        self._message.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.setStyleSheet(BUTTON_STYLE)
        edit = buttons.addButton("Edit", QDialogButtonBox.ButtonRole.AcceptRole)
        assert edit is not None
        buttons.accepted.connect(self._open)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)
        layout.addWidget(note)
        layout.addWidget(self._field)
        layout.addWidget(self._message)
        layout.addStretch(1)
        layout.addWidget(buttons)
        # Not before: see NewPasswordDialog.
        edit.setDefault(True)
        self._field.setFocus()
        apply_frame(self)

    def _open(self) -> None:
        password = take_text(self._field)
        issue = password_problem(password)
        if issue:
            self._message.setText(issue)
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self._opened = store.load(self._data_dir, password), password
        except (GpgError, store.StoreError) as exc:
            self._message.setText(str(exc))
            self._field.setFocus()
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.accept()

    def done(self, result: int) -> None:
        self._field.setText("")
        super().done(result)

    def take(self) -> tuple[store.Loaded, str]:
        """The file and the master password, once. The dialog keeps neither."""
        opened, self._opened = self._opened, None
        assert opened is not None
        return opened
