"""The Edit screen and the lock, driven through the main window."""

import os
from unittest import mock

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel

from credexpress import config, main_window, messages, store
from credexpress.config import Settings
from credexpress.entries import parse
from credexpress.main_window import MainWindow

from .helpers import PASSWORD, SECRET, TEXT
from .test_screens import WithWindow, settings_item

Key, Ctrl = Qt.Key, Qt.KeyboardModifier.ControlModifier
Shift = Qt.KeyboardModifier.ShiftModifier
Button = messages.Button
ADDED = ">New, dave, FAKE-new\u00a0pw\n"
QUESTION = "Display and Edit All Passwords now?"


class Editing(WithWindow):
    def setUp(self):
        super().setUp()
        self.page = self.window._edit_page
        self.edit = self.page._edit
        # A window that goes away with its editor open keeps the lock until the app ends.
        self.addCleanup(self.window._edit_lock.release)
        self.unlock()
        self.open()

    def open(self, answer=Button.Yes):
        """Press Edit, answer its warning, and return the text of every warning shown."""
        with mock.patch.object(messages, "warning", return_value=answer) as warning:
            self.search._edit_button.click()
        return [call.args[2] for call in warning.call_args_list]

    def add(self):
        cursor = self.edit.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.insertText(ADDED)

    def answering(self, answer):
        return mock.patch.object(messages, "question", return_value=answer)

    def on_disk(self):
        return store.load(self.dir, PASSWORD).text

    def shown(self):
        return self.window._screens.currentWidget()

    def lock_is_free(self):
        other = store.EditLock()
        try:
            other.acquire()
        except store.EditorBusy:
            return False
        other.release()
        return True

    def assert_nothing_kept(self):
        self.assertEqual((self.edit.text(), self.page._password), ("", ""))
        self.assertEqual(self.page._find.text(), "")
        self.assertFalse(self.page.is_open())
        self.assertTrue(self.lock_is_free())


class Opening(Editing):
    def test_shows_the_whole_file(self):
        self.assertIs(self.shown(), self.page)
        self.assertEqual(self.edit.text(), TEXT)
        self.assertFalse(self.page._save_button.isEnabled())
        self.assertFalse(self.lock_is_free())

    def test_reads_the_file_afresh(self):
        self.page._cancel()
        self.write("# newer\n")
        self.open()
        self.assertEqual(self.edit.text(), "# newer\n")

    def test_it_asks_once_and_never_for_the_password(self):
        self.page._cancel()
        self.assertEqual(self.open(), [QUESTION])
        self.assertIs(self.shown(), self.page)

    def test_anything_but_yes_shows_nothing(self):
        self.page._cancel()
        # NoButton is what a box closed by Escape or the idle lock can answer.
        for answer in (Button.No, Button.NoButton):
            with self.subTest(answer=answer), mock.patch.object(store, "load") as load:
                self.assertEqual(self.open(answer), [QUESTION])
                load.assert_not_called()
                self.assertIs(self.shown(), self.search)
                self.assert_nothing_kept()

    def test_a_file_replaced_by_one_with_another_password(self):
        self.page._cancel()
        self.write("# theirs\n", "another FAKE password")
        _, problem = self.open()
        self.assertIn("different master password", problem)
        self.assertNotIn("FAKE", problem)
        self.assertIs(self.shown(), self.search)
        self.assert_nothing_kept()
        # What the message says to do.
        self.assertIn("Close CredExpress and open it again", problem)
        self.assertTrue(self.window.close())
        again = MainWindow(Settings(self.dir, True))
        self.addCleanup(again.deleteLater)
        self.addCleanup(again._edit_lock.release)
        again._unlock_page._field.setText("another FAKE password")
        again._unlock_page._unlock_button.click()
        with mock.patch.object(messages, "warning", return_value=Button.Yes):
            again._search_page._edit_button.click()
        self.assertEqual(again._edit_page._edit.text(), "# theirs\n")

    def test_a_file_that_is_gone(self):
        self.page._cancel()
        os.rename(self.path, self.path + ".moved")
        self.assertEqual(len(self.open()), 2)
        self.assertIs(self.shown(), self.search)
        self.assert_nothing_kept()

    def test_only_one_editor(self):
        self.page._cancel()
        other = store.EditLock()
        other.acquire()
        shown = self.open()
        other.release()
        self.assertEqual(len(shown), 1)
        self.assertIn("another window", shown[0])
        self.assertIs(self.shown(), self.search)

    def test_text_the_editor_would_change_is_not_opened(self):
        self.page._cancel()
        self.write(">A, b, FAKE\u2029x\n")
        _, problem = self.open()
        self.assertIn("characters that the editor would change", problem)
        self.assertNotIn("FAKE", problem)
        self.assertIs(self.shown(), self.search)
        self.assert_nothing_kept()


class OpeningAtTheSelectedEntry(Editing):
    def reopen(self, row, text=None):
        """Select a row of the list and press Edit, with `text` as the file if given."""
        self.page._cancel()
        if text is not None:
            self.search.load(parse(text))
            self.write(text)
        self.search._list.setCurrentItem(self.search._list.topLevelItem(row))
        self.open()

    def found(self):
        cursor = self.edit.textCursor()
        return cursor.blockNumber() + 1, cursor.selectedText(), self.page._count.text()

    def test_its_service_is_searched_for(self):
        self.reopen(2)
        self.assertEqual(self.page._find.text(), "GitHub")
        self.assertEqual(self.found(), (4, "GitHub", "1 of 1"))
        self.assertEqual(len(self.edit.extraSelections()), 1)

    def test_that_very_entry_and_not_an_earlier_match(self):
        self.reopen(1, "# Bank\n>My Bank, a, FAKE1\n>Bank, b, FAKE2\n>Bank, c, FAKE3\n")
        self.assertEqual(self.found(), (3, "Bank", "3 of 4"))
        self.reopen(2)
        self.assertEqual(self.found(), (4, "Bank", "4 of 4"))

    def test_it_is_scrolled_into_view(self):
        text = "".join(f">Service {n:03}, user, FAKE{n}\n" for n in range(300))
        for row in (299, 150, 0):
            with self.subTest(row=row):
                self.reopen(row, text)
                self.assertEqual(self.found(), (row + 1, f"Service {row:03}", "1 of 1"))
                viewport = self.edit.viewport()
                assert viewport is not None
                self.assertTrue(viewport.rect().contains(self.edit.cursorRect()))

    def test_it_is_in_view_the_very_first_time_too(self):
        # Before the editor has been shown once, it doesn't have its real size.
        self.write("".join(f">Service {n:03}, user, FAKE{n}\n" for n in range(300)))
        self.assertTrue(self.window.close())
        self.window = MainWindow(Settings(self.dir, True))
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window._edit_lock.release)
        self.window.show()
        self.unlock_page, self.search = self.window._unlock_page, self.window._search_page
        self.page, self.edit = self.window._edit_page, self.window._edit_page._edit
        self.unlock()
        self.search._list.setCurrentItem(self.search._list.topLevelItem(200))
        self.open()
        self.assertEqual(self.found(), (201, "Service 200", "1 of 1"))
        viewport = self.edit.viewport()
        assert viewport is not None
        self.assertTrue(viewport.rect().contains(self.edit.cursorRect()))

    def test_a_stray_key_does_not_change_the_text(self):
        self.reopen(2)
        self.assertIs(self.window.focusWidget(), self.page._find)
        QTest.keyClicks(self.window.focusWidget(), "mail")
        self.assertEqual(self.page._find.text(), "mail")
        self.assertFalse(self.page.has_changes())

    def test_a_file_that_has_changed_since(self):
        for text, expected in (
            ("# one\n>GitHub, bob, FAKE\n", (2, "GitHub", "1 of 1")),
            ("# none\n", (1, "", "Not found")),
        ):
            with self.subTest(text=text):
                self.page._cancel()
                self.search.load(parse(TEXT))
                self.search._list.setCurrentItem(self.search._list.topLevelItem(2))
                self.write(text)
                self.open()
                self.assertEqual(self.found(), expected)

    def test_nothing_to_search_for(self):
        for text in ("# no entries\n", "\n>, no service name, FAKE\n"):
            with self.subTest(text=text):
                self.reopen(0, text)
                self.assertEqual(self.page._find.text(), "")
                self.assertEqual(self.found(), (1, "", ""))
                self.assertIs(self.window.focusWidget(), self.edit)


class Saving(Editing):
    def test_saves_returns_to_search_and_refreshes_it(self):
        self.add()
        self.page._save_button.click()
        self.assertEqual(self.on_disk(), TEXT + ADDED)
        self.assertIs(self.shown(), self.search)
        self.assertIn(("New", "dave"), self.rows())
        self.assertIn("Saved", self.search._status.text())
        self.assert_nothing_kept()

    def test_failure_keeps_the_editor_and_its_text(self):
        self.add()
        self.write("theirs")
        with mock.patch.object(messages, "critical") as critical:
            self.page._save_button.click()
        self.assertIn("changed by something else", critical.call_args.args[2])
        self.assertNotIn("FAKE", critical.call_args.args[2])
        self.assertIs(self.shown(), self.page)
        self.assertEqual(self.edit.text(), TEXT + ADDED)
        self.assertEqual(self.on_disk(), "theirs")

    def test_cancel_without_changes_asks_nothing(self):
        with self.answering(Button.Cancel) as question:
            self.page._cancel_button.click()
        question.assert_not_called()
        self.assertIs(self.shown(), self.search)
        self.assertEqual(len(self.rows()), 3)
        self.assert_nothing_kept()

    def test_a_change_that_was_undone_is_not_a_change(self):
        self.add()
        self.edit.undo()
        self.assertFalse(self.page.has_changes())
        self.assertFalse(self.page._save_button.isEnabled())

    def test_cancel_with_changes(self):
        cases = {
            Button.Cancel: (self.page, TEXT),
            Button.NoButton: (self.page, TEXT),
            Button.Save: (self.search, TEXT + ADDED),
            Button.Discard: (self.search, TEXT + ADDED),
        }
        self.add()
        for answer, (screen, disk) in cases.items():
            with self.subTest(answer=answer), self.answering(answer):
                if not self.page.is_open():
                    self.open()
                    self.edit.textCursor().insertText("FAKE extra")
                self.page._cancel_button.click()
                self.assertIs(self.shown(), screen)
                self.assertEqual(self.on_disk(), disk)
        self.assert_nothing_kept()


class Closing(Editing):
    def test_without_changes(self):
        self.assertTrue(self.window.close())
        self.assert_nothing_kept()

    def test_with_changes(self):
        self.add()
        with self.answering(Button.Cancel):
            self.assertFalse(self.window.close())
        self.assertEqual(self.edit.text(), TEXT + ADDED)
        with (
            self.answering(Button.Save),
            mock.patch.object(messages, "critical"),
            mock.patch.object(store, "save", side_effect=store.StoreError("disk full")),
        ):
            self.assertFalse(self.window.close())
        self.assertEqual(self.edit.text(), TEXT + ADDED)
        with self.answering(Button.Save):
            self.assertTrue(self.window.close())
        self.assertEqual(self.on_disk(), TEXT + ADDED)

    def test_while_locked_saving_is_not_offered(self):
        self.add()
        self.window.lock()
        with self.answering(Button.Cancel) as question:
            self.assertFalse(self.window.close())
        self.assertFalse(question.call_args.args[3] & Button.Save)
        self.assertEqual(self.edit.text(), TEXT + ADDED)
        with self.answering(Button.Discard):
            self.assertTrue(self.window.close())
        self.assertEqual(self.on_disk(), TEXT)


class KeepingThePassword(Editing):
    def test_only_until_locking(self):
        self.page._cancel()
        self.assertEqual(self.window._password, PASSWORD)
        self.window._idle.idle.emit()
        self.assertEqual(self.window._password, "")

    def test_not_beside_edits_that_are_locked_away(self):
        self.add()
        self.window.lock()
        self.assertEqual(self.window._password, "")
        self.unlock("wrong")
        self.assertEqual(self.window._password, "")
        self.unlock()
        self.page._save_button.click()
        # So that Edit works again afterwards without asking for it.
        self.assertEqual(self.open(), [QUESTION])
        self.assertEqual(self.edit.text(), TEXT + ADDED)

    def test_not_after_closing(self):
        self.assertTrue(self.window.close())
        self.assertEqual(self.window._password, "")


class Locking(Editing):
    def test_without_changes_everything_is_dropped(self):
        self.window._idle.idle.emit()
        self.assertIs(self.shown(), self.unlock_page)
        self.assertEqual(self.rows(), [])
        self.assert_nothing_kept()

    def test_unsaved_edits_wait_for_the_right_password(self):
        self.add()
        self.page._find.setText("bank")
        self.window._idle.idle.emit()
        self.assertIs(self.shown(), self.unlock_page)
        self.assertIn("unsaved changes", self.unlock_page._caption.text())
        self.assertEqual(self.edit.toPlainText(), "")
        self.assertEqual((self.rows(), self.search._entries), ([], ()))

        self.unlock("wrong")
        self.assertIs(self.shown(), self.unlock_page)
        self.assertEqual(self.unlock_page._message.text(), "Wrong master password.")
        # Even if the file is gone by now.
        os.rename(self.path, self.path + ".moved")
        self.unlock()
        os.rename(self.path + ".moved", self.path)
        self.assertIs(self.shown(), self.page)
        self.assertEqual(self.edit.text(), TEXT + ADDED)
        self.assertEqual(self.page._password, PASSWORD)

        self.page._save_button.click()
        self.assertEqual(self.on_disk(), TEXT + ADDED)
        self.assertEqual(len(self.rows()), 4)
        self.window.lock()
        self.assertIn("Master password for", self.unlock_page._caption.text())
        self.unlock()
        self.assertIs(self.shown(), self.search)

    def test_locking_twice_loses_nothing(self):
        self.add()
        self.window.lock()
        self.window.lock()
        self.unlock()
        self.assertEqual(self.edit.text(), TEXT + ADDED)

    def lock_during(self, action):
        """Run something that opens a real dialog, and go idle while it is open."""
        seen = []

        def go():
            seen.append(QApplication.activeModalWidget())
            self.window._idle.idle.emit()

        QTimer.singleShot(50, go)
        action()
        self.assertIsNotNone(seen[0])
        self.assertIsNone(QApplication.activeModalWidget())
        self.assertIs(self.shown(), self.unlock_page)

    def test_the_question_about_unsaved_changes_is_closed_as_a_cancel(self):
        self.add()
        self.lock_during(self.page._cancel_button.click)
        self.assertEqual(self.on_disk(), TEXT)
        self.unlock()
        self.assertEqual(self.edit.text(), TEXT + ADDED)

    def test_the_warning_before_editing_is_closed_as_a_no(self):
        self.page._cancel()
        self.lock_during(self.search._edit_button.click)
        self.assertEqual(self.edit.text(), "")
        self.assert_nothing_kept()

    def test_the_quoting_list_is_shown_again_if_nobody_saw_it(self):
        self.window.lock()
        self.window._settings = Settings(self.dir, False)
        self.lock_during(self.unlock)
        self.assertFalse(self.window._settings.quoting_checked)

    def test_settings_is_closed_when_something_is_unlocked(self):
        self.add()
        self.lock_during(settings_item(self.window).trigger)
        self.unlock()
        self.assertEqual(self.edit.text(), TEXT + ADDED)

    def test_so_is_its_folder_chooser(self):
        def browse():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, main_window.SettingsDialog)
            dialog._browse()

        QTimer.singleShot(10, browse)
        self.lock_during(settings_item(self.window).trigger)
        self.assert_nothing_kept()

    def test_unsaved_edits_are_still_saved_where_they_came_from(self):
        other = os.path.join(self.dir, "other")
        os.mkdir(other)

        def choose(dialog):
            dialog._folder.setText(other)
            dialog._save()
            return dialog.result()

        self.add()
        self.window.lock()
        with mock.patch.object(main_window.SettingsDialog, "exec", choose):
            settings_item(self.window).trigger()
        self.assertEqual(config.load_settings()[0].data_dir, other)
        self.assertIn("unsaved changes", self.unlock_page._caption.text())
        self.unlock()
        self.page._save_button.click()
        self.assertEqual(self.on_disk(), TEXT + ADDED)
        self.assertEqual(os.listdir(other), [])
        # Edit reads the file again, from the same folder.
        self.assertEqual(self.open(), [QUESTION])
        self.assertEqual(self.edit.text(), TEXT + ADDED)

    def test_settings_is_left_open_on_the_unlock_screen(self):
        self.window.lock()

        def run(dialog):
            self.window._idle.idle.emit()
            return dialog.DialogCode.Rejected

        with (
            mock.patch.object(main_window.hardening, "set_memory_readable"),
            mock.patch.object(main_window.SettingsDialog, "exec", run),
            mock.patch.object(MainWindow, "lock") as lock,
        ):
            settings_item(self.window).trigger()
            lock.assert_not_called()
            self.window._idle.idle.emit()
            lock.assert_called_once()


class Finding(Editing):
    def setUp(self):
        super().setUp()
        # Opening the editor has searched for the selected entry.
        self.page._find.setText("")
        self.edit.load("bank one\nBANK two\nx bank\n")
        self.edit.setFocus()

    def here(self):
        return self.edit.textCursor().blockNumber() + 1, self.page._count.text()

    def test_typing_finds_and_enter_moves_on_and_wraps(self):
        QTest.keyClicks(self.page._find, "bank")
        self.assertEqual(self.here(), (1, "1 of 3"))
        self.assertEqual(len(self.edit.extraSelections()), 3)
        seen = []
        for modifier in (Qt.KeyboardModifier.NoModifier,) * 3 + (Shift,) * 2:
            QTest.keyClick(self.page._find, Key.Key_Return, modifier)
            seen.append(self.here()[1])
        self.assertEqual(seen, ["2 of 3", "3 of 3", "1 of 3", "3 of 3", "2 of 3"])
        self.assertEqual(self.here()[0], 2)
        self.assertEqual(self.page._line.text(), "Line 2")

    def test_typing_more_stays_at_the_same_match(self):
        self.edit.select(9, 9)
        for letters, expected in (("ba", "2 of 3"), ("nk t", "1 of 1")):
            QTest.keyClicks(self.page._find, letters)
            self.assertEqual(self.here(), (2, expected))

    def test_buttons_and_nothing_found(self):
        self.assertFalse(self.page._next_button.isEnabled())
        self.page._find.setText("bank")
        self.page._next_button.click()
        self.assertEqual(self.here(), (2, "2 of 3"))
        self.page._previous_button.click()
        self.assertEqual(self.here(), (1, "1 of 3"))
        self.page._find.setText("zzz")
        self.assertEqual(self.page._count.text(), "Not found")
        self.assertFalse(self.page._next_button.isEnabled())
        self.assertEqual(self.edit.extraSelections(), [])

    def test_text_changed_since(self):
        self.page._find.setText("bank")
        self.edit.select(0, 0)
        self.edit.textCursor().insertText("bank ")
        self.assertTrue(self.page._refind.isActive())
        QTest.qWait(200)
        self.assertEqual(self.page._count.text(), "4 found")
        self.page._find_next()
        self.assertEqual(self.here(), (1, "2 of 4"))

    def test_finding_changes_nothing(self):
        before = self.edit.text()
        self.page._find.setText("bank")
        self.page._find_next()
        self.assertEqual(self.edit.text(), before)

    def test_what_was_searched_for_is_dropped(self):
        self.page._find.setText("FAKE")
        self.page.close_editor()
        self.assertEqual(self.page._find.text(), "")
        self.page._find.undo()
        self.assertEqual(self.page._find.text(), "")

    def test_ctrl_f_takes_the_selection_along(self):
        self.edit.select(14, 17)
        with mock.patch.object(self.edit, "hasFocus", return_value=True):
            self.page._start_find()
        self.assertEqual(self.page._find.text(), "two")
        self.assertEqual(self.here(), (2, "1 of 1"))


class Secrets(Editing):
    def test_labels_and_titles_never_show_any(self):
        self.edit.selectAll()
        self.edit.copy()
        self.page._find.setText("FAKE")
        text = " ".join(label.text() for label in self.window.findChildren(QLabel))
        for secret in (SECRET, "FAKE", PASSWORD, "gh-pass"):
            self.assertNotIn(secret, text + self.window.windowTitle())
