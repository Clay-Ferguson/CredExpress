"""The Settings dialog: which folder holds the credential file.

Save stays disabled until `config.problem()` has nothing to say about what's typed,
the same rule the startup check uses, and a hint under the field says what is still
wrong, so the dialog explains itself when it opens unasked on a first run.

The desktop's folder chooser only works while the app's memory is readable. Once a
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
    Settings,
    nearest_existing_dir,
    normalize,
    problem,
    save_settings,
)
from .style import BUTTON_STYLE, button, field_style

# Wide enough for a typical home-folder path without scrolling the field.
MIN_WIDTH = 640


class SettingsDialog(QDialog):
    """Edit the data folder. Accepted only once saved."""

    def __init__(
        self,
        settings: Settings,
        load_error: str | None = None,
        desktop_chooser: bool = True,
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

        caption = QLabel("Data folder, where creds.md.gpg is kept:")
        self._folder = QLineEdit(settings.data_dir)
        self._folder.setStyleSheet(field_style("QLineEdit"))
        self._folder.textChanged.connect(self._validate)
        caption.setBuddy(self._folder)
        browse = button("Browse…")
        # Enter in the field should mean Save, not "open a chooser".
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        # The padded button is taller than a line edit; matched, they read as one.
        self._folder.setMinimumHeight(browse.sizeHint().height())
        row = QHBoxLayout()
        row.addWidget(self._folder, 1)
        row.addWidget(browse)
        layout.addWidget(caption)
        layout.addLayout(row)

        self._hint = QLabel()
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)
        layout.addStretch(1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.setStyleSheet(BUTTON_STYLE)
        self._save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        # Not before it is in the dialog: see password_dialog.NewPasswordDialog.
        self._save_button.setDefault(True)

        self._validate()
        apply_frame(self)

    def _current(self) -> Settings:
        return self._saved.with_data_dir(normalize(self._folder.text()))

    def _validate(self) -> None:
        issue = problem(self._current())
        self._save_button.setEnabled(issue is None)
        self._hint.setText(issue or "")

    def settings(self) -> Settings:
        """What was saved, or what the dialog opened with if it was cancelled."""
        return self._saved

    def _browse(self) -> None:
        options = QFileDialog.Option.ShowDirsOnly
        if not self._desktop_chooser:
            options |= QFileDialog.Option.DontUseNativeDialog
        start = nearest_existing_dir(self._folder.text())
        chosen = QFileDialog.getExistingDirectory(self, "Data folder", start, options)
        if chosen:
            self._folder.setText(chosen)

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
