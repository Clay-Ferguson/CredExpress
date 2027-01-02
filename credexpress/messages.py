"""Message boxes in the app's own window frame.

Drop-in replacements for `QMessageBox.critical()`, `warning()`, `information()` and
`question()`, with the same arguments and results. The static ones build and run
their box in a single call, leaving nothing to hand to `windowchrome.apply_frame()`,
so they would show the system's title bar beside a framed window. These build the
box, frame it, and run it.

Never pass a password, or anything else from an entry but its service name.
"""

from __future__ import annotations

from collections.abc import Sequence

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)
from windowchrome import apply_buttons, apply_frame, apply_scrollbars, text_area_background

from . import UI_POINT_SIZE
from .style import BUTTON_STYLE, SCROLLBAR_HANDLE, list_style

Button = QMessageBox.StandardButton


def _show(
    icon: QMessageBox.Icon,
    parent: QWidget | None,
    title: str,
    text: str,
    buttons: Button,
    default: Button,
) -> Button:
    box = QMessageBox(icon, title, text, buttons, parent)
    # Left to guess, Qt would treat a path or service name containing "<b>" as markup.
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setDefaultButton(default)
    apply_buttons(box)
    apply_frame(box)
    return Button(box.exec())


def critical(
    parent: QWidget | None,
    title: str,
    text: str,
    buttons: Button = Button.Ok,
    default: Button = Button.NoButton,
) -> Button:
    return _show(QMessageBox.Icon.Critical, parent, title, text, buttons, default)


def warning(
    parent: QWidget | None,
    title: str,
    text: str,
    buttons: Button = Button.Ok,
    default: Button = Button.NoButton,
) -> Button:
    return _show(QMessageBox.Icon.Warning, parent, title, text, buttons, default)


def information(
    parent: QWidget | None,
    title: str,
    text: str,
    buttons: Button = Button.Ok,
    default: Button = Button.NoButton,
) -> Button:
    return _show(QMessageBox.Icon.Information, parent, title, text, buttons, default)


def question(
    parent: QWidget | None,
    title: str,
    text: str,
    buttons: Button = Button.Yes | Button.No,
    default: Button = Button.NoButton,
) -> Button:
    return _show(QMessageBox.Icon.Question, parent, title, text, buttons, default)


def listing(parent: QWidget | None, title: str, text: str, items: Sequence[str]) -> None:
    """`text` above a scrolling list, for more names than a message box can hold."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    font = dialog.font()
    font.setPointSize(UI_POINT_SIZE)
    dialog.setFont(font)

    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    names = QListWidget()
    names.setStyleSheet(list_style("QListWidget"))
    names.addItems(items)
    apply_scrollbars(names, text_area_background(), SCROLLBAR_HANDLE)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
    buttons.setStyleSheet(BUTTON_STYLE)
    buttons.accepted.connect(dialog.accept)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(10, 10, 10, 10)
    layout.setSpacing(10)
    layout.addWidget(label)
    layout.addWidget(names, 1)
    layout.addWidget(buttons)
    frame = apply_frame(dialog)
    dialog.resize(560, 420 + frame.title_bar.height())
    dialog.exec()
