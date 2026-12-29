import contextlib
import io
import subprocess
import sys
import unittest
from unittest import mock

from PyQt6.QtWidgets import QApplication

from credexpress import __main__ as main
from credexpress import config
from credexpress.config import Settings

app = QApplication.instance() or QApplication([])


def fail():
    try:
        {}["FAKE-secret"]  # noqa: B018
    except KeyError as exc:
        raise ValueError("FAKE-secret in a message") from exc


class Errors(unittest.TestCase):
    def setUp(self):
        try:
            fail()
        except ValueError as exc:
            self.info = (type(exc), exc, exc.__traceback__)

    def check(self, text):
        self.assertIn("ValueError", text)
        self.assertRegex(text, r"test_startup\.py, line \d+")
        self.assertNotIn("FAKE", text)

    def test_the_message_is_neither_shown_nor_printed(self):
        printed = io.StringIO()
        with (
            mock.patch.object(sys, "__stderr__", printed),
            mock.patch.object(main.messages, "critical") as critical,
        ):
            main._report_unhandled(*self.info)
        self.check(printed.getvalue())
        self.check(critical.call_args.args[2])

    def test_errors_python_can_only_print(self):
        printed = io.StringIO()
        event = mock.Mock(exc_type=self.info[0], exc_value=self.info[1])
        event.exc_traceback = self.info[2]
        with mock.patch.object(sys, "__stderr__", printed):
            main._report_unraisable(event)
        self.check(printed.getvalue())

    def test_a_slot_that_raises_is_reported_and_does_not_end_the_app(self):
        code = (
            "import sys\n"
            "from PyQt6.QtCore import QTimer\n"
            "from PyQt6.QtWidgets import QApplication\n"
            "from credexpress import __main__ as main\n"
            "main.messages.critical = lambda *args: print('dialog', args[2])\n"
            "sys.excepthook = main._report_unhandled\n"
            "app = QApplication([])\n"
            "def slot(): raise ValueError('FAKE-secret')\n"
            "QTimer.singleShot(0, slot)\n"
            "QTimer.singleShot(50, lambda: (print('still here'), app.quit()))\n"
            "app.exec()\n"
        )
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        self.assertIn("still here", done.stdout)
        self.assertIn("dialog Something went wrong", done.stdout)
        self.assertIn("ValueError", done.stderr)
        self.assertNotIn("FAKE", done.stdout + done.stderr)


class Startup(unittest.TestCase):
    def test_settings_open_first_only_when_needed(self):
        with mock.patch.object(main, "SettingsDialog") as dialog:
            dialog.return_value.exec.return_value = 0
            with mock.patch.object(main, "load_settings", return_value=(Settings("/tmp"), None)):
                self.assertEqual(main.ensure_settings(), Settings("/tmp"))
            dialog.assert_not_called()
            with mock.patch.object(main, "load_settings", return_value=(Settings(), None)):
                self.assertIsNone(main.ensure_settings())
            dialog.assert_called_once()

    def test_memory_is_protected_before_the_first_password_prompt(self):
        order = mock.Mock()
        with (
            mock.patch.object(sys, "argv", ["credexpress"]),
            mock.patch.object(sys, "excepthook"),
            mock.patch.object(sys, "unraisablehook"),
            mock.patch.object(main, "QApplication", order.app),
            mock.patch.object(main, "hardening", order.hardening),
            mock.patch.object(main, "ensure_settings", order.settings),
            mock.patch.object(main, "MainWindow", order.window),
        ):
            main.main()
        names = [call[0] for call in order.mock_calls]
        wanted = [
            "hardening.disable_core_dumps",
            "hardening.leave_accessibility_service",
            "app",
            "settings",
            "hardening.set_memory_readable",
            "window",
        ]
        self.assertEqual([name for name in names if name in wanted], wanted)
        order.hardening.set_memory_readable.assert_called_once_with(False)

    def test_unexpected_arguments_are_refused(self):
        with (
            mock.patch.object(sys, "argv", ["credexpress", "x"]),
            mock.patch.object(sys, "excepthook"),
            mock.patch.object(sys, "unraisablehook"),
            mock.patch.object(main, "hardening"),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit),
        ):
            main.main()

    def test_the_config_never_mentions_a_secret(self):
        self.assertEqual(config.Settings._fields, ("data_dir", "quoting_checked"))
