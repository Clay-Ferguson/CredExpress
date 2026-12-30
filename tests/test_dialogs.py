"""Enter has to press the right button in each dialog.

GNOME puts Cancel first, and Qt makes the first button the default one unless it is
told otherwise in time. The offscreen platform uses another order, which hides that,
so these ask for GNOME's.
"""

import os

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton

from credexpress import config, messages
from credexpress.config import Settings
from credexpress.main_window import MainWindow
from credexpress.password_dialog import NewPasswordDialog
from credexpress.settings_dialog import SettingsDialog

from .helpers import WithDataDir
from .test_screens import app


class Height(WithDataDir):
    # Not in EnterKey, whose stylesheet makes the text small enough to fit on one line.
    def test_settings_never_cuts_off_its_messages(self):
        for path, error in ((self.path, None), ("", None), ("", "broken " * 60)):
            for in_use in (False, True):
                with self.subTest(path=path, error=bool(error), in_use=in_use):
                    dialog = SettingsDialog(Settings(path), error, in_use=in_use)
                    self.addCleanup(dialog.deleteLater)
                    dialog.show()
                    # Settled first, or the smallest size isn't known yet.
                    QTest.qWait(20)
                    # As small as it goes, which is what a desktop may make it.
                    dialog.resize(dialog.minimumSize())
                    QTest.qWait(20)
                    for label in dialog.findChildren(QLabel):
                        if label.wordWrap() and label.text():
                            needed = label.heightForWidth(label.width())
                            self.assertGreaterEqual(label.height(), needed, label.text())


class EnterKey(WithDataDir):
    def setUp(self):
        super().setUp()
        app.setStyleSheet("QDialogButtonBox { button-layout: 3; }")
        self.addCleanup(app.setStyleSheet, "")

    def run_dialog(self, dialog, fill):
        """Show it for real, let `fill` type and name the field Enter is pressed in."""
        self.addCleanup(dialog.deleteLater)
        QTimer.singleShot(20, lambda: QTest.keyClick(fill(dialog), Qt.Key.Key_Return))
        # In case Enter didn't close it.
        QTimer.singleShot(1500, dialog.reject)
        return dialog.exec() == dialog.DialogCode.Accepted

    def test_the_order_is_gnomes(self):
        dialog = NewPasswordDialog()
        dialog.show()
        buttons = {b.text().replace("&", ""): b.x() for b in dialog.findChildren(QPushButton)}
        self.assertLess(buttons["Cancel"], buttons["Create"])
        dialog.close()

    def test_enter_does_not_open_the_editor_but_yes_does(self):
        window = MainWindow(Settings(self.path, True))
        self.addCleanup(window.deleteLater)

        def answer(press):
            def act():
                box = QApplication.activeModalWidget()
                assert isinstance(box, QMessageBox)
                self.assertEqual(box.icon(), QMessageBox.Icon.Warning)
                self.assertEqual(box.text(), "Display and Edit All Passwords now?")
                press(box)

            QTimer.singleShot(20, act)
            return window._confirm_editing()

        self.assertFalse(answer(lambda box: QTest.keyClick(box, Qt.Key.Key_Return)))
        self.assertFalse(answer(lambda box: QTest.keyClick(box, Qt.Key.Key_Escape)))
        yes = QMessageBox.StandardButton.Yes
        self.assertTrue(answer(lambda box: box.button(yes).click()))

    def test_new_password(self):
        def fill(dialog):
            dialog._first.setText("pw")
            dialog._second.setText("pw")
            return dialog._second

        self.assertTrue(self.run_dialog(NewPasswordDialog(), fill))

    def test_settings(self):
        dialog = SettingsDialog(Settings(self.path))
        self.assertTrue(self.run_dialog(dialog, lambda dialog: dialog._file))
        self.assertEqual(config.load_settings()[0].creds_file, self.path)

    def test_settings_refuses_a_file_that_is_not_gpg(self):
        dialog = SettingsDialog(Settings(self.path))
        self.assertEqual(dialog._hint.text(), "")

        def fill(dialog):
            dialog._file.setText(os.path.join(self.dir, "creds.txt"))
            self.assertIn("must end with .gpg", dialog._hint.text())
            self.assertFalse(dialog._save_button.isEnabled())
            return dialog._file

        self.assertFalse(self.run_dialog(dialog, fill))

    def test_listing(self):
        seen = []

        def press():
            dialog = QApplication.activeModalWidget()
            assert dialog is not None
            QTest.keyClick(dialog, Qt.Key.Key_Return)
            seen.append(dialog.isVisible())

        QTimer.singleShot(20, press)
        messages.listing(None, "x", "x", ["a"])
        self.assertEqual(seen, [False])
