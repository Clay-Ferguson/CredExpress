"""The editor's text area and Find field.

Both can hold passwords, so neither may put anything on the clipboard as ordinary
text. See `clipboard.py` for why.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PyQt6 import sip
from PyQt6.QtCore import QMimeData, Qt, pyqtSignal
from PyQt6.QtGui import (
    QClipboard,
    QColor,
    QFontDatabase,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PyQt6.QtWidgets import (
    QApplication,
    QLineEdit,
    QPlainTextDocumentLayout,
    QPlainTextEdit,
    QTextEdit,
    QWidget,
)
from windowchrome import apply_scrollbars

from . import input_method
from .clipboard import SecretClipboard, SecretText
from .style import SCROLLBAR_HANDLE, field_background, field_border, field_style

# Larger than the buttons around it: monospace faces read a shade smaller than a
# proportional one at the same point size.
TEXT_POINT_SIZE = 16

# In pixels. Qt's own is 1, which is hard to see.
CURSOR_WIDTH = 3

# Every match is marked in this color, on light and dark themes alike.
MATCH_BACKGROUND = QColor("#f6d32d")
MATCH_TEXT = QColor("#000000")


NBSP = "\u00a0"
# What Qt uses between the lines of a document.
QT_LINE_BREAK = "\u2029"


class SecretEdit(QPlainTextEdit):
    """A plain text editor that gives back exactly the text it was given."""

    def __init__(self, clipboard: SecretClipboard, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._clipboard = clipboard
        # Every copy made from here that Qt hasn't deleted yet.
        self._copies: list[SecretText] = []
        # While locked, the document with the text in it, and where the cursor was.
        self._away: tuple[QTextDocument, int, int] | None = None

        self.setAccessibleName("Credentials")
        self.setInputMethodHints(self.inputMethodHints() | input_method.SENSITIVE)
        # The desktop's own fixed-width face, asked for rather than named.
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPointSize(TEXT_POINT_SIZE)
        self.setFont(font)
        palette = QApplication.palette()
        # The selection colors are spelled out so that the current match stays easy to
        # see while the Find field has focus, when a theme would fade them.
        self.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {field_background().name()};"
            f" border: 1px solid {field_border()};"
            f" selection-background-color: {palette.color(QPalette.ColorRole.Highlight).name()};"
            f" selection-color: {palette.color(QPalette.ColorRole.HighlightedText).name()}; }}"
        )
        apply_scrollbars(self, field_background(), SCROLLBAR_HANDLE)
        self._row_color = palette.color(QPalette.ColorRole.Highlight)
        self._row_color.setAlpha(75)
        # Qt repaints only around the cursor when it moves, not the whole row.
        self.cursorPositionChanged.connect(self.viewport().update)
        self.setDocument(self._new_document())

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Tint the row the cursor is in, all of it if it wraps, behind the text."""
        row = self.blockBoundingGeometry(self.textCursor().block())
        row.translate(0, self.contentOffset().y())
        row.setWidth(self.viewport().width())
        painter = QPainter(self.viewport())
        painter.fillRect(row, self._row_color)
        painter.end()
        super().paintEvent(event)

    def inputMethodQuery(self, query: Qt.InputMethodQuery) -> Any:
        if query in input_method.HIDDEN:
            return input_method.HIDDEN[query]
        return super().inputMethodQuery(query)

    def _new_document(self) -> QTextDocument:
        """An empty document that belongs to this widget. Qt deletes the one it makes
        itself as soon as another takes its place, which `put_away()` depends on."""
        document = QTextDocument(self)
        layout = QPlainTextDocumentLayout(document)
        # Set here because it belongs to the document, not to the widget.
        layout.setCursorWidth(CURSOR_WIDTH)
        document.setDocumentLayout(layout)
        document.setDefaultFont(self.font())
        return document

    # -- the text ----------------------------------------------------------

    def text(self) -> str:
        """The text, exactly. Not toPlainText(), which turns non-breaking spaces into
        ordinary ones and so could silently change a password."""
        document = self._away[0] if self._away else self.document()
        assert document is not None
        return document.toRawText().replace(QT_LINE_BREAK, "\n")

    def load(self, text: str) -> bool:
        """Show `text`. False if the editor can't hold it unchanged."""
        self.setPlainText(text)
        return self.text() == text

    def clear_all(self) -> None:
        """Drop the text, its undo history, and what was copied from it, except for
        the latest Ctrl+C, which can still be pasted elsewhere until its time is up."""
        self.bring_back()
        self.setExtraSelections([])
        self.setPlainText("")
        for copy in self._copies:
            copy.leave_editor()
            if not self._clipboard.is_current(copy):
                copy.withdraw()
        self._copies = []

    def put_away(self) -> None:
        """Take the text out of the widget altogether, keeping it, its undo history and
        the cursor for `bring_back()`."""
        if self._away is None:
            cursor, document = self.textCursor(), self.document()
            assert document is not None
            self._away = document, cursor.anchor(), cursor.position()
            self.setExtraSelections([])
            self.setDocument(self._new_document())

    def bring_back(self) -> None:
        if self._away is not None:
            blank = self.document()
            document, anchor, position = self._away
            self._away = None
            self.setDocument(document)
            if blank is not None:
                blank.deleteLater()
            self.select(anchor, position)

    # -- finding -----------------------------------------------------------

    def find_all(self, wanted: str) -> list[tuple[int, int]]:
        """Where `wanted` occurs, ignoring case, as (start, end) document positions."""
        document = self.document()
        assert document is not None
        # Qt's find() sees the document's non-breaking spaces as ordinary ones, so the
        # search has to use ordinary ones to match either.
        wanted = wanted.replace(NBSP, " ")
        found = []
        cursor = document.find(wanted, QTextCursor(document))
        while not cursor.isNull():
            found.append((cursor.selectionStart(), cursor.selectionEnd()))
            cursor = document.find(wanted, cursor)
        return found

    def select(self, start: int, end: int) -> None:
        cursor = self.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)

    def go_to_line(self, line: int) -> None:
        """Put the cursor at the start of a line, counted from 1. If there is no such
        line, at the start of the text."""
        document = self.document()
        assert document is not None
        # An invalid block, for a line that doesn't exist, has position 0.
        start = document.findBlockByNumber(line - 1).position()
        self.select(start, start)

    def mark(self, places: Sequence[tuple[int, int]]) -> None:
        look = QTextCharFormat()
        look.setBackground(MATCH_BACKGROUND)
        look.setForeground(MATCH_TEXT)
        marks = []
        for start, end in places:
            mark = QTextEdit.ExtraSelection()
            mark.format = look
            mark.cursor = QTextCursor(self.document())
            mark.cursor.setPosition(start)
            mark.cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            marks.append(mark)
        self.setExtraSelections(marks)

    # -- copying and pasting -----------------------------------------------

    def createMimeDataFromSelection(self) -> QMimeData:
        """What Ctrl+C, Cut and the middle-click selection all copy."""
        text = self.textCursor().selectedText().replace(QT_LINE_BREAK, "\n")
        copy = SecretText(text, from_editor=True)
        self._copies = [old for old in self._copies if not sip.isdeleted(old)]
        self._copies.append(copy)
        return copy

    def insertFromMimeData(self, source: QMimeData | None) -> None:
        if isinstance(source, SecretText):
            self.textCursor().insertText(source.inside_text())
            self.ensureCursorVisible()
        else:
            super().insertFromMimeData(source)

    def mousePressEvent(self, event: QMouseEvent | None) -> None:
        """Dropping the selection first means a press can't start dragging it.

        Qt removes dragged text from the editor when it is dropped on another app, and
        that app would have been given nothing, so the text would simply be gone.

        The view must not move before Qt handles the press, or the press lands on
        another line. setTextCursor() scrolls to the cursor, so the cursor goes to where
        the press is, not back to where it was, which may be far away. That can still
        scroll a little, for a line only partly in view, so the scrolling is undone.
        """
        if (
            event is not None
            and event.button() == Qt.MouseButton.LeftButton
            and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            and self.textCursor().hasSelection()
        ):
            bar = self.verticalScrollBar()
            assert bar is not None
            top = bar.value()
            self.setTextCursor(self.cursorForPosition(event.position().toPoint()))
            bar.setValue(top)
        super().mousePressEvent(event)


class FindField(QLineEdit):
    """Where the text to find is typed. It may well be part of a password.

    A QLineEdit copies ordinary text, and offers no single place to change that as the
    editor does, so each way of copying from it is taken over here.
    """

    next_wanted = pyqtSignal()
    previous_wanted = pyqtSignal()
    left = pyqtSignal()

    def __init__(self, clipboard: SecretClipboard, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._clipboard = clipboard
        self.setAccessibleName("Find")
        self.setPlaceholderText("Find")
        self.setInputMethodHints(self.inputMethodHints() | input_method.SENSITIVE)
        self.setStyleSheet(field_style("QLineEdit"))
        # Its Copy and Cut would copy ordinary text, and its Paste would get nothing.
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setDragEnabled(False)

    def inputMethodQuery(self, query: Qt.InputMethodQuery) -> Any:
        if query in input_method.HIDDEN:
            return input_method.HIDDEN[query]
        return super().inputMethodQuery(query)

    def keyPressEvent(self, event: QKeyEvent | None) -> None:
        if event is None:
            return
        if event.matches(QKeySequence.StandardKey.Copy):
            self._copy()
        elif event.matches(QKeySequence.StandardKey.Cut):
            self._copy()
            self.del_()
        elif event.matches(QKeySequence.StandardKey.Paste):
            source = QApplication.clipboard().mimeData()
            if source is not None:
                ours = isinstance(source, SecretText)
                self.insert(source.inside_text() if ours else source.text())
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            backwards = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            (self.previous_wanted if backwards else self.next_wanted).emit()
        elif event.key() == Qt.Key.Key_Escape:
            self.left.emit()
        else:
            super().keyPressEvent(event)

    def _copy(self) -> None:
        if self.hasSelectedText():
            self._clipboard.copy(self.selectedText())

    def mouseReleaseEvent(self, event: QMouseEvent | None) -> None:
        super().mouseReleaseEvent(event)
        # Qt has just made what was selected the middle-click selection, as ordinary text.
        clipboard = QApplication.clipboard()
        if self.hasSelectedText() and clipboard.supportsSelection():
            clipboard.setMimeData(SecretText(self.selectedText()), QClipboard.Mode.Selection)
