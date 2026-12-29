"""The menu bar, and the User Guide it opens."""

import re
from unittest import mock

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QPushButton
from windowchrome import WindowFrame, close_markdown_windows, heading_slugs

from credexpress import help as guide
from credexpress.main_window import MainWindow

from .test_editing import Button, Editing
from .test_screens import WithWindow

GUIDE = guide.DOCS_DIR / "USER_GUIDE.md"


def menus(window):
    """Each menu by its title, and its items by their text."""
    found = {}
    for title in window.menuBar().actions():
        found[title.text()] = {item.text(): item for item in title.menu().actions()}
    return found


class Menus(WithWindow):
    def test_what_is_in_them(self):
        self.assertEqual(
            {title: list(items) for title, items in menus(self.window).items()},
            {"&File": ["E&xit"], "&Options": ["&Settings", "&User Guide"]},
        )

    def test_settings_has_no_button_any_more(self):
        buttons = [button.text() for button in self.window.findChildren(QPushButton)]
        self.assertNotIn("Settings", buttons)

    def test_settings_is_for_the_unlock_screen_only(self):
        settings = menus(self.window)["&Options"]["&Settings"]
        self.assertTrue(settings.isEnabled())
        self.unlock()
        self.assertFalse(settings.isEnabled())
        with mock.patch.object(MainWindow, "_open_settings") as opened:
            settings.trigger()
        opened.assert_not_called()
        self.window.lock()
        self.assertTrue(settings.isEnabled())

    def test_exit_closes_the_window(self):
        menus(self.window)["&File"]["E&xit"].trigger()
        self.assertFalse(self.window.isVisible())

    def test_an_open_menu_does_not_stop_the_idle_lock(self):
        self.unlock()
        menu = self.window.menuBar().actions()[1].menu()
        menu.popup(self.window.mapToGlobal(self.window.rect().center()))
        self.assertIs(QApplication.activePopupWidget(), menu)
        self.window._idle.idle.emit()
        self.assertIsNone(QApplication.activePopupWidget())
        self.assertFalse(self.unlocked())


class Exit(Editing):
    def test_it_asks_about_unsaved_changes(self):
        leave = menus(self.window)["&File"]["E&xit"]
        self.add()
        with self.answering(Button.Cancel) as question:
            leave.trigger()
        question.assert_called_once()
        self.assertTrue(self.window.isVisible())
        self.assertIs(self.shown(), self.page)
        with self.answering(Button.Discard):
            leave.trigger()
        self.assertFalse(self.window.isVisible())
        self.assert_nothing_kept()


class UserGuide(WithWindow):
    def setUp(self):
        super().setUp()
        self.addCleanup(close_markdown_windows)

    def open(self):
        """Choose Options > User Guide, and return the windows showing it."""
        menus(self.window)["&Options"]["&User Guide"].trigger()
        return [w for w in QApplication.topLevelWidgets() if self.is_guide(w)]

    def is_guide(self, widget):
        return widget.isVisible() and widget.windowTitle() == "User Guide — CredExpress"

    def test_it_opens_once_in_the_apps_frame(self):
        self.assertEqual(self.open(), self.open())
        (dialog,) = self.open()
        self.assertIsNotNone(dialog.findChild(WindowFrame))
        self.assertFalse(dialog.isModal())
        self.assertIn("The master password can't be recovered.", dialog.view.toPlainText())

    def test_its_pictures_are_shown(self):
        """Qt leaves out any picture that has no description between its brackets."""
        (dialog,) = self.open()
        shown = set()
        block = dialog.view.document().begin()
        while block.isValid():
            piece = block.begin()
            while not piece.atEnd():
                look = piece.fragment().charFormat()
                if look.isImageFormat():
                    shown.add(look.toImageFormat().name())
                piece += 1
            block = block.next()
        written = re.findall(r"!\[.*\]\(([^)]+)\)", GUIDE.read_text(encoding="utf-8"))
        self.assertEqual(shown, set(written))
        self.assertTrue(shown)

    def test_all_of_it_is_laid_out(self):
        (dialog,) = self.open()
        QTest.qWait(50)
        document = dialog.view.document()
        layout, block, flat = document.documentLayout(), document.begin(), []
        while block.isValid():
            if block.text() and layout.blockBoundingRect(block).height() == 0:
                flat.append(block.text())
            block = block.next()
        self.assertEqual(flat, [])

    def test_locking_leaves_it_open_and_closing_does_not(self):
        self.unlock()
        (dialog,) = self.open()
        self.window.lock()
        self.assertTrue(dialog.isVisible())
        self.window.close()
        self.assertFalse(dialog.isVisible())

    def test_every_link_and_picture_in_it_exists(self):
        text = GUIDE.read_text(encoding="utf-8")
        headings = re.findall(r"^#+ (.+)$", text, re.MULTILINE)
        anchors = {f"#{slug}" for slug in heading_slugs(headings)}
        targets = re.findall(r"\]\(([^)]+)\)", text)
        self.assertTrue(targets)
        for target in targets:
            with self.subTest(target):
                found = target in anchors or (GUIDE.parent / target).is_file()
                self.assertTrue(found)
