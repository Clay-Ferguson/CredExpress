"""Input methods get what is typed, but are never told what a field already holds."""

import unittest

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QInputMethodEvent, QInputMethodQueryEvent
from PyQt6.QtWidgets import QApplication

from credexpress.clipboard import SecretClipboard
from credexpress.editor import FindField, SecretEdit
from credexpress.password_dialog import password_field

from .test_screens import app  # noqa: F401 - the QApplication

SECRET = "FAKE-secret"
Query = Qt.InputMethodQuery


class WhatInputMethodsSee(unittest.TestCase):
    def fields(self):
        clipboard = SecretClipboard()
        edit = SecretEdit(clipboard)
        edit.load(f"# x\n>A, b, {SECRET}\n")
        edit.select(5, 12)
        password = password_field("x")
        password.setText(SECRET)
        find = FindField(clipboard)
        find.setText(SECRET)
        find.selectAll()
        return {"editor": edit, "password": password, "find": find}

    def test_nothing_that_is_in_the_field(self):
        for name, field in self.fields().items():
            for query in Query:
                if query in (Query.ImQueryAll, Query.ImQueryInput, Query.ImPlatformData):
                    continue
                with self.subTest(field=name, query=query.name):
                    event = QInputMethodQueryEvent(query)
                    QApplication.sendEvent(field, event)
                    answer = event.value(query)
                    self.assertNotIn("FAKE", str(answer))
                    self.assertNotIn(">A", str(answer))
                    if query in (Query.ImCursorPosition, Query.ImAnchorPosition):
                        # Otherwise they would point into text that isn't there.
                        self.assertEqual(answer, 0)
            field.deleteLater()

    def test_typing_with_one_still_works(self):
        for name, field in self.fields().items():
            with self.subTest(field=name):
                event = QInputMethodEvent()
                event.setCommitString("é漢")
                QApplication.sendEvent(field, event)
                text = field.text()
                self.assertIn("é漢", text)
            field.deleteLater()
