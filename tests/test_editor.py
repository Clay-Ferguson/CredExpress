"""The editor's text area and Find field on their own."""

import unittest
from unittest import mock

from PyQt6.QtCore import QMimeData, QPoint, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from credexpress import clipboard
from credexpress.clipboard import CLEAR_SECONDS, SecretClipboard, SecretText
from credexpress.editor import CURSOR_WIDTH, FindField, SecretEdit

from .test_clipboard import Clock, paste

app = QApplication.instance() or QApplication([])
Key, Ctrl = Qt.Key, Qt.KeyboardModifier.ControlModifier


def on_clipboard():
    return QApplication.clipboard().mimeData()


class WithEditor(Clock):
    def setUp(self):
        super().setUp()
        self.clip = SecretClipboard()
        self.addCleanup(self.clip.deleteLater)
        self.edit = SecretEdit(self.clip)
        self.addCleanup(self.edit.deleteLater)
        self.focus = True
        self.edit.show()

    def press(self, letter):
        QTest.keyClick(self.edit, getattr(Key, f"Key_{letter}"), Ctrl)


class CurrentRow(WithEditor):
    def tinted(self):
        """The numbers of the rows with a tint at their right end, past the text."""
        QApplication.processEvents()
        viewport = self.edit.viewport()
        assert viewport is not None
        image = viewport.grab().toImage()
        plain = image.pixelColor(image.width() - 5, image.height() - 5)
        rows = []
        for number in range(self.edit.blockCount()):
            block = self.edit.document().findBlockByNumber(number)
            box = self.edit.blockBoundingGeometry(block).translated(self.edit.contentOffset())
            ends = (int(box.top()) + 3, int(box.bottom()) - 3)
            if all(image.pixelColor(image.width() - 5, y) != plain for y in ends):
                rows.append(number)
        return rows

    def test_only_the_row_with_the_cursor_is_tinted(self):
        self.edit.resize(400, 400)
        self.edit.load("one\n\n" + "wrapped " * 12 + "\nlast")
        for place, row in ((0, 0), (4, 1), (60, 2), (5, 2), (len(self.edit.text()), 3)):
            with self.subTest(place=place):
                self.edit.select(place, place)
                self.assertEqual(self.tinted(), [row])


class Cursor(WithEditor):
    def test_it_stays_thick(self):
        for step in (lambda: self.edit.load("one"), self.edit.put_away, self.edit.bring_back,
                     self.edit.clear_all):
            step()
            self.assertEqual(self.edit.cursorWidth(), CURSOR_WIDTH)


class ExactText(WithEditor):
    def test_comes_back_exactly(self):
        odd = "tab\t\"q\" \\ é 😀 \u2028 \x0b\x0c."
        for text in ("", "a", "a\nb\n", "\n\n", "\u00a0x\u00a0\n", odd):
            with self.subTest(text=text):
                self.assertTrue(self.edit.load(text))
                self.assertEqual(self.edit.text(), text)

    def test_text_the_editor_would_change_is_refused(self):
        self.assertFalse(self.edit.load("FAKE\u2029pw"))

    def test_loading_cannot_be_undone_into_an_empty_file(self):
        self.edit.load("text")
        self.edit.undo()
        self.assertEqual(self.edit.text(), "text")

    def test_put_away_leaves_nothing_in_the_widget_and_loses_nothing(self):
        self.edit.load("one\ntwo\n")
        self.edit.select(4, 7)
        self.edit.textCursor().insertText("2\u00a0😀")
        self.edit.select(1, 3)
        text = self.edit.text()
        self.edit.put_away()
        self.edit.put_away()
        self.assertEqual(self.edit.toPlainText(), "")
        self.assertEqual(self.edit.text(), text)
        self.edit.bring_back()
        self.assertEqual(self.edit.text(), text)
        self.assertEqual(self.edit.textCursor().selectedText(), "ne")
        self.edit.undo()
        self.assertEqual(self.edit.text(), "one\ntwo\n")

    def test_clearing_leaves_nothing_even_while_put_away(self):
        self.edit.load("FAKE")
        self.edit.put_away()
        self.edit.clear_all()
        self.edit.undo()
        self.assertEqual(self.edit.text(), "")


class Copying(WithEditor):
    def setUp(self):
        super().setUp()
        self.edit.load("one FAKE\u00a0pw\nthree")
        self.edit.select(4, 11)

    def test_copy_is_refused_to_the_desktop_and_then_runs_out(self):
        self.press("C")
        self.assertIsInstance(on_clipboard(), SecretText)
        self.assertEqual(paste(on_clipboard()), "")
        self.focus = False
        self.time += 1
        self.assertEqual(paste(on_clipboard()), "FAKE\u00a0pw")
        self.time += CLEAR_SECONDS
        self.assertEqual(paste(on_clipboard()), "")

    def test_copying_in_the_editor_starts_the_countdown(self):
        seen = []
        self.clip.remaining.connect(seen.append)
        self.press("C")
        self.assertEqual(seen, [CLEAR_SECONDS])
        self.time += CLEAR_SECONDS
        self.clip._tick()
        self.assertEqual(seen[-1], 0)

    def test_cut_text_can_be_pasted_back_long_after_the_time_is_up(self):
        self.press("X")
        self.assertEqual(self.edit.text(), "one \nthree")
        self.time += CLEAR_SECONDS * 10
        self.clip._tick()
        self.press("V")
        self.assertEqual(self.edit.text(), "one FAKE\u00a0pw\nthree")

    def test_lines_are_copied_with_ordinary_line_breaks(self):
        self.press("A")
        self.press("C")
        self.focus = False
        self.time += 1
        self.assertEqual(paste(on_clipboard()), "one FAKE\u00a0pw\nthree")

    def test_pasting_from_another_app(self):
        other = QMimeData()
        other.setText("their\u00a0text\nx")
        QApplication.clipboard().setMimeData(other)
        self.press("V")
        self.assertEqual(self.edit.text(), "one their\u00a0text\nx\nthree")

    def test_middle_click_selection_ends_with_the_editor_but_a_copy_does_not(self):
        selection = self.edit.createMimeDataFromSelection()
        self.press("C")
        copy = on_clipboard()
        self.edit.clear_all()
        self.focus = False
        self.time += 1
        self.assertEqual((paste(selection), selection.inside_text()), ("", ""))
        self.assertEqual(paste(copy), "FAKE\u00a0pw")
        self.time += CLEAR_SECONDS
        self.assertEqual(copy.inside_text(), "")

    def test_text_cannot_be_dragged_out(self):
        inside = QPointF(self.edit.cursorRect().center())
        self.edit.selectAll()
        event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            inside,
            inside,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.edit.mousePressEvent(event)
        self.assertFalse(self.edit.textCursor().hasSelection())


class Clicking(WithEditor):
    def setUp(self):
        super().setUp()
        # Not a whole number of lines high, so that the last one is partly in view.
        self.edit.resize(600, 407)
        self.edit.load("\n".join(f"line {n} " + "word " * (n % 60) for n in range(1000)))

    def test_a_click_after_scrolling_lands_where_it_was_made(self):
        view, bar = self.edit.viewport(), self.edit.verticalScrollBar()
        for selected in (0, 4):
            for y in (100, view.height() - 2):
                with self.subTest(selected=selected, y=y):
                    self.edit.select(0, selected)
                    bar.setValue(bar.maximum() // 2)
                    app.processEvents()
                    point = QPoint(100, y)
                    wanted = self.edit.cursorForPosition(point)
                    self.assertGreater(wanted.blockNumber(), 100)
                    QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=point)
                    self.assertEqual(self.edit.textCursor().position(), wanted.position())
                    self.assertFalse(self.edit.textCursor().hasSelection())
                    self.assertTrue(view.rect().contains(self.edit.cursorRect().center()))


class Finding(WithEditor):
    def found(self, text, wanted):
        self.edit.load(text)
        places = self.edit.find_all(wanted)
        words = []
        for place in places:
            self.edit.select(*place)
            words.append(self.edit.textCursor().selectedText())
        return words

    def test_finds_every_occurrence_ignoring_case(self):
        found = self.found("Bank\nx bank BANKbank", "bank")
        self.assertEqual(found, ["Bank", "bank", "BANK", "bank"])

    def test_symbols_are_taken_literally(self):
        self.assertEqual(self.found("a.c abc a.c \\", "a.c"), ["a.c", "a.c"])
        self.assertEqual(self.found("x \\ y", "\\"), ["\\"])

    def test_positions_are_right_after_an_emoji(self):
        self.assertEqual(self.found("😀😀 pw 😀 pw", "pw"), ["pw", "pw"])

    def test_either_kind_of_space_finds_either(self):
        for wanted in ("a b", "a\u00a0b"):
            self.assertEqual(self.found("a b a\u00a0b", wanted), ["a b", "a\u00a0b"])

    def test_nothing(self):
        self.assertEqual(self.found("abc", ""), [])
        self.assertEqual(self.found("abc", "x"), [])


class Field(WithEditor):
    def setUp(self):
        super().setUp()
        self.field = FindField(self.clip)
        self.addCleanup(self.field.deleteLater)

    def test_takes_text_copied_in_the_editor(self):
        self.edit.load("FAKE")
        self.edit.selectAll()
        self.press("C")
        QTest.keyClick(self.field, Key.Key_V, Ctrl)
        self.assertEqual(self.field.text(), "FAKE")

    def test_never_copies_ordinary_text(self):
        for key, left in ((Key.Key_C, "FAKE"), (Key.Key_X, "")):
            self.field.setText("FAKE")
            self.field.selectAll()
            QTest.keyClick(self.field, key, Ctrl)
            data = on_clipboard()
            assert isinstance(data, SecretText)
            self.assertEqual((data.inside_text(), self.field.text()), ("FAKE", left))
            self.assertEqual(paste(data), "")

    def test_nor_as_the_middle_click_selection(self):
        self.field.setText("FAKE")
        self.field.show()
        with (
            mock.patch.object(clipboard.QApplication, "clipboard") as get,
            mock.patch.object(self.field, "hasSelectedText", return_value=True),
            mock.patch.object(self.field, "selectedText", return_value="FAKE"),
        ):
            get.return_value.supportsSelection.return_value = True
            QTest.mouseClick(self.field, Qt.MouseButton.LeftButton)
        (call,) = get.return_value.setMimeData.call_args_list
        self.assertIsInstance(call.args[0], SecretText)


if __name__ == "__main__":
    unittest.main()
