"""The Unlock screen: the master password, or creating the file if there is none."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPainter, QPaintEvent
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, hardening, store
from .config import ICON
from .gpg import DamagedFile, GpgError, password_problem
from .password_dialog import NewPasswordDialog, password_field, take_text
from .style import PRIMARY_BUTTON_STYLE, button

# The logo's width and height on the screen, where there is room for it. The file has
# twice as many pixels, which keeps it sharp on a high-resolution display.
LOGO_SIZE = 128

# Extra space on the left and right of the password field and the text above and below
# it, on top of the window's own narrow margin, so that the field doesn't run from one
# border to the other.
FIELD_SIDE_MARGIN = 80


class _Logo(QWidget):
    """The app's logo, centered. In a small window it shrinks, down to nothing, where a
    QLabel would keep its size and cut off the warnings above it."""

    def __init__(self) -> None:
        super().__init__()
        self._icon = QIcon(ICON)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)

    def sizeHint(self) -> QSize:
        return QSize(LOGO_SIZE, LOGO_SIZE)

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 0)

    def paintEvent(self, a0: QPaintEvent | None) -> None:
        # Keeps the picture's shape, and centers it.
        self._icon.paint(QPainter(self), self.rect())


def _label() -> QLabel:
    made = QLabel()
    # The text can include a path, which Qt might otherwise take for markup.
    made.setTextFormat(Qt.TextFormat.PlainText)
    made.setWordWrap(True)
    return made


class UnlockPage(QWidget):
    # The decrypted text and the master password, each as an `object` so that Qt makes
    # no copy of its own. Neither is kept here.
    unlocked = pyqtSignal(object, object)
    # The master password, which was right for the edits waiting behind this screen.
    edits_unlocked = pyqtSignal(object)

    def __init__(self, path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._path = path
        self._check_edits: Callable[[str], bool] | None = None
        # Whether a password has been typed here since the app started, right or wrong.
        self.password_seen = False

        self._logo = _Logo()
        self._caption = _label()
        self._field = password_field("Master password")
        self._field.returnPressed.connect(self._unlock)
        self._field.textChanged.connect(self._note_password)
        self._message = _label()
        self._attach_warning = _label()
        self._attach_warning.setText(
            "Warning: this computer's settings let any program you run read the master "
            f"password while {APP_NAME} uses it. The User Guide, under Unlocking, explains "
            "how to change that."
        )
        self._plain_warning = _label()
        self._unlock_button = button("Unlock", PRIMARY_BUTTON_STYLE)
        self._unlock_button.clicked.connect(self._unlock)
        self._create_button = button("Create it…")
        self._create_button.clicked.connect(self._create)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        buttons.addWidget(self._create_button)
        buttons.addWidget(self._unlock_button)

        prompt = QVBoxLayout()
        prompt.setContentsMargins(FIELD_SIDE_MARGIN, 0, FIELD_SIDE_MARGIN, 0)
        prompt.setSpacing(10)
        prompt.addWidget(self._caption)
        prompt.addWidget(self._field)
        prompt.addWidget(self._message)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self._attach_warning)
        layout.addWidget(self._plain_warning)
        layout.addStretch(1)
        layout.addWidget(self._logo)
        layout.addStretch(1)
        layout.addLayout(prompt)
        layout.addStretch(2)
        layout.addLayout(buttons)
        self.refresh()

    def _note_password(self, text: str) -> None:
        self.password_seen = self.password_seen or bool(text)

    def wait_for_edits(self, check: Callable[[str], bool] | None) -> None:
        """While unsaved edits are locked away, `check` says whether a password is the
        one they were opened with. None once there are none.

        Checked against that password and not the file, which may have been changed or
        removed since.
        """
        self._check_edits = check
        self.refresh()

    def refresh(self, path: str | None = None) -> None:
        """Look for the file again, and start over with an empty field. `path` is the
        credential file to use from now on, if that has changed."""
        if path is not None:
            self._path = path
        waiting = self._check_edits is not None
        exists = waiting or store.has_creds(self._path)
        if waiting:
            caption = "Locked with unsaved changes. Enter the master password to go back to them:"
        elif exists:
            caption = "Master Password"
        else:
            caption = f"There is no {self._path} yet."
        self._caption.setText(caption)
        self._field.setText("")
        self._field.setVisible(exists)
        self._unlock_button.setVisible(exists)
        self._create_button.setVisible(not exists)
        self._message.setText("")

        # Only a warning: the user may have a reason for the setting, and needs root to
        # change it. Shown here because it has to be seen before the password is typed.
        self._attach_warning.setVisible(hardening.programs_can_attach())
        plain = store.plain_file(self._path)
        self._plain_warning.setVisible(plain is not None)
        self._plain_warning.setText(
            f"Warning: {plain} is not encrypted, so any program can read it. "
            f"{APP_NAME} has not opened or changed it. Once you are "
            "sure you don't need it, delete it yourself."
        )
        (self._field if exists else self._create_button).setFocus()

    def _unlock(self) -> None:
        # The file may have come or gone since the page was shown.
        if self._check_edits is None and not store.has_creds(self._path):
            self.refresh()
            return
        password = take_text(self._field)
        issue = password_problem(password)
        if issue:
            self._message.setText(issue)
            return
        if self._check_edits is not None:
            if self._check_edits(password):
                self.edits_unlocked.emit(password)
            else:
                self._message.setText("Wrong master password.")
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            text = store.load(self._path, password).text
        except (GpgError, store.StoreError) as exc:
            message = str(exc)
            if isinstance(exc, DamagedFile):
                message += " If there is a bak folder beside it, that holds earlier versions."
            self._message.setText(message)
            self._field.setFocus()
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._message.setText("")
        self.unlocked.emit(text, password)

    def _create(self) -> None:
        self.password_seen = True
        dialog = NewPasswordDialog(self.window())
        if dialog.exec() != NewPasswordDialog.DialogCode.Accepted:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            store.create(self._path, dialog.take_password())
            message = "Created. Enter the new master password to open it."
        except (GpgError, store.StoreError) as exc:
            message = str(exc)
        finally:
            QApplication.restoreOverrideCursor()
        self.refresh()
        self._message.setText(message)
