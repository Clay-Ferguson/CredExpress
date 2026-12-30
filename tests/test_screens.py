"""The screens, driven the way a user would, without a display."""

import os
import sys
from unittest import mock

from PyQt6.QtCore import Qt, qInstallMessageHandler
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QLabel, QLineEdit, QWidget

from credexpress import config, hardening, main_window, store, unlock_page
from credexpress.config import Settings
from credexpress.main_window import MainWindow
from credexpress.password_dialog import NewPasswordDialog, password_field, take_text
from credexpress.settings_dialog import SettingsDialog

from .helpers import PASSWORD, SECRET, TEXT, WithDataDir


def _qt_message(kind, context, message):
    # The offscreen platform says this for every window with a minimum size.
    if message and "propagateSizeHints" not in message:
        print(message, file=sys.stderr)


qInstallMessageHandler(_qt_message)
app = QApplication.instance() or QApplication([])
Key = Qt.Key


def settings_item(window):
    options = window.menuBar().actions()[1].menu()
    return next(item for item in options.actions() if item.text() == "&Settings")


class WithWindow(WithDataDir):
    def setUp(self):
        super().setUp()
        config.save_settings(Settings(self.path, True))
        self.window = MainWindow(Settings(self.path, True))
        self.window.show()
        self.addCleanup(self.window.deleteLater)
        self.unlock_page = self.window._unlock_page
        self.search = self.window._search_page
        self.copied = []
        patch = mock.patch.object(self.window._clipboard, "copy", self.copied.append)
        patch.start()
        self.addCleanup(patch.stop)

    def unlock(self, password=PASSWORD):
        self.unlock_page._field.setText(password)
        QTest.keyClick(self.unlock_page._field, Key.Key_Return)

    def unlocked(self):
        return self.window._screens.currentWidget() is self.search

    def rows(self):
        items = map(self.search._list.topLevelItem, range(self.search._list.topLevelItemCount()))
        return [(item.text(0), item.text(1)) for item in items if item is not None]


class Unlocking(WithWindow):
    def test_logo_is_centered_above_the_password(self):
        page = self.unlock_page
        # Qt says nothing about a picture it couldn't load.
        self.assertTrue(page._logo._icon.availableSizes())
        self.assertEqual(page._logo.height(), unlock_page.LOGO_SIZE)
        self.assertLess(page._logo.geometry().bottom(), page._caption.geometry().top())
        self.assertLessEqual(abs(page._logo.geometry().center().x() - page.rect().center().x()), 1)

    def test_logo_makes_way_for_the_warnings(self):
        with open(os.path.join(self.dir, "creds.md"), "w", encoding="utf-8") as handle:
            handle.write("fake")
        # A page of its own, laid out directly: processing events here can crash on
        # windows that earlier tests left to be deleted.
        with mock.patch.object(hardening, "programs_can_attach", return_value=True):
            page = unlock_page.UnlockPage(self.path)
        self.addCleanup(page.deleteLater)
        layout = page.layout()
        needed = layout.heightForWidth(500) - unlock_page.LOGO_SIZE
        page.resize(500, needed)
        layout.activate()
        self.assertEqual(page.height(), needed)
        self.assertEqual(page._logo.height(), 0)
        for warning in (page._attach_warning, page._plain_warning):
            self.assertFalse(warning.isHidden())
            self.assertGreaterEqual(warning.height(), warning.heightForWidth(500))

    def test_right_password(self):
        self.unlock()
        self.assertTrue(self.unlocked())
        self.assertEqual(self.unlock_page._field.text(), "")

    def test_wrong_password(self):
        self.unlock("wrong")
        self.assertFalse(self.unlocked())
        self.assertEqual(self.unlock_page._message.text(), "Wrong master password.")
        self.assertEqual(self.unlock_page._field.text(), "")

    def test_each_kind_of_bad_file_has_its_own_message(self):
        damaged = bytearray(self.raw())
        damaged[-10] ^= 1
        for data, words in ((bytes(damaged), "damaged"), (b"plain text", "isn't a password")):
            with self.subTest(words):
                with open(self.path, "wb") as handle:
                    handle.write(data)
                self.unlock()
                self.assertFalse(self.unlocked())
                self.assertIn(words, self.unlock_page._message.text())

    def test_empty_password_does_not_run_gpg(self):
        with mock.patch.object(store, "load") as load:
            self.unlock("")
        load.assert_not_called()

    def test_unencrypted_file_is_named(self):
        self.assertFalse(self.unlock_page._plain_warning.isVisible())
        open(os.path.join(self.dir, "creds.md"), "w").close()
        self.unlock_page.refresh()
        self.assertTrue(self.unlock_page._plain_warning.isVisible())
        self.assertIn("creds.md is not encrypted", self.unlock_page._plain_warning.text())

    def test_warns_while_other_programs_can_attach(self):
        for allowed in (True, False):
            with (
                self.subTest(allowed),
                mock.patch.object(hardening, "programs_can_attach", return_value=allowed),
            ):
                self.unlock_page.refresh()
                self.assertEqual(self.unlock_page._attach_warning.isVisible(), allowed)
        # Only a warning.
        self.unlock()
        self.assertTrue(self.unlocked())

    def test_creating_the_file(self):
        os.unlink(self.path)
        self.unlock_page.refresh()
        self.assertFalse(self.unlock_page._field.isVisible())

        def fill(dialog):
            dialog._first.setText("new pw")
            dialog._second.setText("new pw")
            dialog._accept()
            return QDialog.DialogCode.Accepted

        with mock.patch.object(unlock_page.NewPasswordDialog, "exec", fill):
            self.unlock_page._create_button.click()
        self.assertTrue(self.unlock_page._field.isVisible())
        self.unlock("new pw")
        self.assertTrue(self.unlocked())
        self.assertEqual(self.search._status.text(), "There are no entries yet.")


class Searching(WithWindow):
    def setUp(self):
        super().setUp()
        self.unlock()

    def test_lists_service_and_username_in_file_order(self):
        expected = [("Example Bank", "alice"), ("Mail", "none"), ("GitHub", "bob@example.com")]
        self.assertEqual(self.rows(), expected)

    def test_unreadable_lines_are_given_by_number_only(self):
        self.assertTrue(self.search._problems.isVisible())
        self.assertTrue(self.search._problems.text().startswith("Line 6 couldn't be read."))
        self.assertNotIn("only one comma", self.search._problems.text())

    def test_no_widget_holds_a_password(self):
        self.search._copy_password()
        shown = [self.window.windowTitle(), repr(self.rows())]
        for widget in self.window.findChildren(QWidget):
            shown += [widget.toolTip(), widget.accessibleName(), widget.accessibleDescription()]
            if isinstance(widget, QLabel | QLineEdit):
                shown.append(widget.text())
        everything = "\n".join(shown)
        for secret in (SECRET, "FAKE", "mail-password", "gh-pass", PASSWORD):
            self.assertNotIn(secret, everything)

    def test_typing_filters_and_enter_copies_the_password(self):
        QTest.keyClicks(self.search._search, "HUB")
        self.assertEqual(self.rows(), [("GitHub", "bob@example.com")])
        QTest.keyClick(self.search._search, Key.Key_Return)
        self.assertEqual(self.copied, ["gh-pass"])

    def test_arrows_move_the_list_from_the_search_field(self):
        QTest.keyClick(self.search._search, Key.Key_Down)
        QTest.keyClick(self.search._search, Key.Key_Down)
        QTest.keyClick(self.search._search, Key.Key_Up)
        QTest.keyClick(self.search._search, Key.Key_Return)
        self.assertEqual(self.copied, ["mail-password"])

    def test_buttons_copy_exactly_what_the_file_says(self):
        self.search._password_button.click()
        self.search._username_button.click()
        self.assertEqual(self.copied, [SECRET, "alice"])

    def test_an_empty_username_cannot_be_copied(self):
        QTest.keyClicks(self.search._search, "mail")
        self.assertFalse(self.search._username_button.isEnabled())
        self.assertTrue(self.search._password_button.isEnabled())

    def test_nothing_found(self):
        QTest.keyClicks(self.search._search, "zzz")
        QTest.keyClick(self.search._search, Key.Key_Return)
        self.assertEqual((self.rows(), self.copied), ([], []))
        self.assertFalse(self.search._password_button.isEnabled())

    def test_status_says_what_was_copied_and_when_it_clears(self):
        self.search._copy_password()
        self.window._clipboard.remaining.emit(17)
        self.assertEqual(
            self.search._status.text(), "Password for Example Bank copied. Clears in 17 s."
        )
        self.window._clipboard.remaining.emit(0)
        self.assertIn("cleared", self.search._status.text())

    def test_locking_drops_everything(self):
        QTest.keyClicks(self.search._search, "bank")
        self.window._idle.idle.emit()
        self.assertFalse(self.unlocked())
        self.assertEqual((self.rows(), self.search._search.text()), ([], ""))
        self.assertEqual((self.search._entries, self.search._shown), ((), []))
        self.assertFalse(self.search._problems.isVisibleTo(self.search))
        self.unlock()
        self.assertEqual(len(self.rows()), 3)

    def test_escape_does_not_close_the_window(self):
        QTest.keyClick(self.search._search, Key.Key_Escape)
        self.assertTrue(self.window.isVisible())


class QuotingCheck(WithWindow):
    def unlock_and_get_listing(self):
        with mock.patch.object(main_window.messages, "listing") as listing:
            self.unlock()
        self.window.lock()
        return listing.call_args

    def test_shown_once_and_names_services_only(self):
        self.window._settings = Settings(self.path, False)
        call = self.unlock_and_get_listing()
        self.assertEqual(call.args[3], ["Example Bank"])
        self.assertNotIn("FAKE", repr(call))
        self.assertEqual(config.load_settings()[0], Settings(self.path, True))
        self.assertIsNone(self.unlock_and_get_listing())

    def test_nothing_to_list(self):
        self.write(TEXT.replace(SECRET, "simple"))
        self.window._settings = Settings(self.path, False)
        self.assertIsNone(self.unlock_and_get_listing())
        self.assertTrue(config.load_settings()[0].quoting_checked)


class SettingsScreen(WithWindow):
    def open(self, action):
        """Open Settings, run `action` on the dialog, and return the order of events."""
        events = []

        def run(dialog):
            events.append(("typed", self.unlock_page._field.text()))
            return action(dialog)

        with (
            mock.patch.object(hardening, "set_memory_readable", events.append),
            mock.patch.object(SettingsDialog, "exec", run),
        ):
            settings_item(self.window).trigger()
        return events

    def test_memory_is_readable_only_while_it_is_open(self):
        events = self.open(lambda dialog: dialog.DialogCode.Rejected)
        self.assertEqual(events, [True, ("typed", ""), False])

    def test_memory_stays_protected_once_a_password_has_been_typed(self):
        def browse(dialog):
            with mock.patch.object(QFileDialog, "getOpenFileName", return_value=("", "")) as choose:
                dialog._browse()
            options = choose.call_args.kwargs["options"]
            self.native = not options & QFileDialog.Option.DontUseNativeDialog
            return dialog.DialogCode.Rejected

        self.open(browse)
        self.assertTrue(self.native)

        def half_typed():
            self.unlock_page._field.setText("half")

        def unlocked_and_locked():
            self.unlock()
            self.window.lock()

        def created():
            with mock.patch.object(unlock_page.NewPasswordDialog, "exec", return_value=0):
                self.unlock_page._create()

        for before in (half_typed, unlocked_and_locked, created):
            with self.subTest(before.__name__):
                self.unlock_page.password_seen = False
                before()
                self.assertEqual(self.open(browse), [("typed", "")])
                # The desktop's own chooser would fail.
                self.assertFalse(self.native)

    def test_browsing_fills_in_the_path(self):
        def browse(dialog):
            chosen = ("/tmp/picked.gpg", "")
            with mock.patch.object(QFileDialog, "getOpenFileName", return_value=chosen):
                dialog._browse()
            self.assertEqual(dialog._file.text(), "/tmp/picked.gpg")
            return dialog.DialogCode.Rejected

        self.open(browse)

    def choose_another(self):
        """Save another file in Settings. Its path, and what the dialog said."""
        other = os.path.join(self.dir, "other.gpg")
        said = []

        def choose(dialog):
            said.extend(label.text() for label in dialog.findChildren(QLabel))
            dialog._file.setText("/nonexistent/creds.gpg")
            self.assertFalse(dialog._save_button.isEnabled())
            dialog._file.setText(other)
            dialog._save()
            return dialog.result()

        self.open(choose)
        self.assertEqual(config.load_settings()[0], Settings(other, False))
        return other, " ".join(said)

    def test_while_unlocked_another_file_waits_for_the_next_start(self):
        self.unlock()
        self.search._search.setFocus()
        _, said = self.choose_another()
        self.assertIn("next time you start", said)
        self.assertTrue(self.unlocked())
        self.assertIs(self.window.focusWidget(), self.search._search)
        self.assertEqual(self.window._settings.creds_file, self.path)
        # Locking isn't a restart.
        self.window.lock()
        self.assertEqual(self.unlock_page._path, self.path)
        self.unlock()
        self.assertTrue(self.unlocked())

    def test_the_quoting_check_does_not_undo_a_waiting_file(self):
        self.unlock()
        other, _ = self.choose_another()
        self.window.lock()
        self.window._settings = Settings(self.path, False)
        with mock.patch.object(main_window.messages, "listing") as listing:
            self.unlock()
        listing.assert_called_once()
        self.assertEqual(config.load_settings()[0], Settings(other, False))

    def test_choosing_another_file(self):
        other, said = self.choose_another()
        self.assertNotIn("next time", said)
        self.assertIn(other, self.unlock_page._caption.text())
        self.assertTrue(self.unlock_page._create_button.isVisible())

    def test_cancelling_over_a_broken_config_keeps_the_file(self):
        with open(config.CONFIG_PATH, "w") as handle:
            handle.write("creds_file: [")
        self.open(lambda dialog: dialog.DialogCode.Rejected)
        self.assertEqual(self.window._settings.creds_file, self.path)
        self.unlock()
        self.assertTrue(self.unlocked())


class PasswordFields(WithDataDir):
    def test_hidden_and_not_learned_from(self):
        field = password_field("x")
        self.assertEqual(field.echoMode(), QLineEdit.EchoMode.Password)
        hints = field.inputMethodHints()
        self.assertTrue(hints & Qt.InputMethodHint.ImhSensitiveData)
        self.assertTrue(hints & Qt.InputMethodHint.ImhNoPredictiveText)

    def test_taking_the_text_leaves_nothing_to_undo(self):
        field = password_field("x")
        QTest.keyClicks(field, "FAKE")
        self.assertEqual(take_text(field), "FAKE")
        field.undo()
        self.assertEqual(field.text(), "")

    def test_new_password_has_to_match(self):
        dialog = NewPasswordDialog()
        self.addCleanup(dialog.deleteLater)
        for first, second, allowed in (
            ("", "", False),
            ("a", "", False),
            ("a", "b", False),
            ("a b\u00a0é", "a b\u00a0é", True),
        ):
            with self.subTest(first=first, second=second):
                dialog._first.setText(first)
                dialog._second.setText(second)
                self.assertEqual(dialog._create.isEnabled(), allowed)
        dialog._create.click()
        self.assertEqual((dialog._first.text(), dialog._second.text()), ("", ""))
        self.assertEqual(dialog.take_password(), "a b\u00a0é")
        self.assertEqual(dialog.take_password(), "")
