"""The Settings dialog: which credential file to use.

Save stays disabled until `config.problem()` has nothing to say about what's typed,
the same rule the startup check uses, and a hint under the field says what is still
wrong, so the dialog explains itself when it opens unasked on a first run.

The desktop's file chooser only works while the app's memory is readable. Once a
password has been typed it stays protected, and Qt's own chooser is used instead: see
`MainWindow._open_settings()`.
"""

from __future__ import annotations

from html import escape

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)
from windowchrome import apply_frame

from . import APP_NAME, UI_POINT_SIZE, messages
from .config import (
    CONFIG_PATH,
    EXTENSION,
    Settings,
    nearest_existing_dir,
    normalize,
    problem,
    save_settings,
)
from .style import BUTTON_STYLE, PRIMARY_BUTTON_STYLE, button, field_style

# Wide enough for a typical home-folder path without scrolling the field.
MIN_WIDTH = 640


class SettingsDialog(QDialog):
    """Edit the path of the credential file. Accepted only once saved."""

    def __init__(
        self,
        settings: Settings,
        load_error: str | None = None,
        desktop_chooser: bool = True,
        in_use: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Settings — {APP_NAME}")
        self.setMinimumWidth(MIN_WIDTH)
        font = self.font()
        font.setPointSize(UI_POINT_SIZE)
        self.setFont(font)

        self._saved = settings
        self._desktop_chooser = desktop_chooser
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        if load_error:
            # Shown first, because Save rewrites the file. Escaped, since the label is
            # rich text and a YAML error is full of the file's own punctuation.
            warning = QLabel(
                f"<b>{escape(CONFIG_PATH)} could not be read</b><br>"
                f"{escape(load_error)}<br>"
                "The field below doesn't reflect that file; saving replaces it."
            )
            warning.setWordWrap(True)
            layout.addWidget(warning)

        caption = QLabel(f"Credential file, with its full path ({EXTENSION}):")
        self._file = QLineEdit(settings.creds_file)
        self._file.setStyleSheet(field_style("QLineEdit"))
        self._file.textChanged.connect(self._validate)
        caption.setBuddy(self._file)
        browse = button("Browse…")
        # Enter in the field should mean Save, not "open a chooser".
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        # The padded button is taller than a line edit; matched, they read as one.
        self._file.setMinimumHeight(browse.sizeHint().height())
        row = QHBoxLayout()
        row.addWidget(self._file, 1)
        row.addWidget(browse)
        layout.addWidget(caption)
        layout.addLayout(row)

        self._hint = QLabel()
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)
        if in_use:
            # `MainWindow._open_settings()` keeps using the current file.
            later = QLabel(
                "Your credential file is in use, so a different one takes effect the "
                f"next time you start {APP_NAME}."
            )
            later.setWordWrap(True)
            later.setContentsMargins(0, 6, 0, 6)
            layout.addWidget(later)
        layout.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.setStyleSheet(BUTTON_STYLE)
        self._save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self._save_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        # Not before it is in the dialog: see password_dialog.NewPasswordDialog.
        self._save_button.setDefault(True)

        # The frame first, because the height set by _validate() includes it.
        apply_frame(self)
        self._validate()

    def _current(self) -> Settings:
        return self._saved.with_creds_file(normalize(self._file.text()))

    def _validate(self) -> None:
        issue = problem(self._current())
        self._save_button.setEnabled(issue is None)
        self._hint.setText(issue or "")
        self._fit_height()

    def _fit_height(self) -> None:
        """Keep the window tall enough for all of its text.

        Qt's own minimum height doesn't allow for text that wraps, so the window could be
        shorter than its messages, which were then cut off at the top and bottom. At the
        smallest width they need the most lines, so that height is enough at any width.
        """
        layout = self.layout()
        assert layout is not None
        # The first is meaningless while no label has text that wraps.
        wrapped = layout.totalHeightForWidth(MIN_WIDTH)
        self.setMinimumHeight(max(wrapped, layout.totalMinimumSize().height()))

    def settings(self) -> Settings:
        """What was saved, or what the dialog opened with if it was cancelled."""
        return self._saved

    def _browse(self) -> None:
        """Pick a file that exists already. The path of a new one has to be typed."""
        options = QFileDialog.Option(0)
        if not self._desktop_chooser:
            options = QFileDialog.Option.DontUseNativeDialog
        start = nearest_existing_dir(self._file.text())
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Credential file", start, f"GPG files (*{EXTENSION})", options=options
        )
        if chosen:
            self._file.setText(chosen)

    def _save(self) -> None:
        """Write the setting, and close only if that worked."""
        settings = self._current()
        # Save is disabled while there's a problem, but a folder can vanish between
        # the last edit and the click.
        if problem(settings):
            self._validate()
            return
        try:
            save_settings(settings)
        except OSError as exc:
            messages.warning(
                self, f"{APP_NAME} — could not save settings", f"{CONFIG_PATH}\n\n{exc}"
            )
            return
        self._saved = settings
        self.accept()
