import unittest
from unittest import mock

from PyQt6.QtCore import QMimeData
from PyQt6.QtWidgets import QApplication

from credexpress import clipboard
from credexpress.clipboard import CLEAR_SECONDS, HOLD_SECONDS, SecretClipboard, SecretText

app = QApplication.instance() or QApplication([])
SECRET = "FAKE-pw \u00a0é\\\""


class Clock(unittest.TestCase):
    """`self.time` is the clock, and `self.focus` whether the app has focus."""

    def setUp(self):
        self.time, self.focus = 1000.0, False
        for where, what, value in (
            (clipboard, "now", lambda: self.time),
            (clipboard.QApplication, "focusWindow", lambda: object() if self.focus else None),
        ):
            patch = mock.patch.object(where, what, value)
            patch.start()
            self.addCleanup(patch.stop)


def paste(data):
    """What Qt sends to an app that asks, for each format it may ask for."""
    answers = {bytes(data.data(name)).decode() for name in clipboard.TEXT_FORMATS}
    answers.add(data.text())
    (answer,) = answers
    return answer


class Answering(Clock):
    def setUp(self):
        super().setUp()
        self.data = SecretText(SECRET)

    def test_a_paste_elsewhere_gets_the_exact_text(self):
        self.time += HOLD_SECONDS
        self.assertEqual(paste(self.data), SECRET)
        self.time += CLEAR_SECONDS - HOLD_SECONDS - 0.01
        self.assertEqual(paste(self.data), SECRET)

    def test_the_desktop_asking_for_its_own_copy_gets_nothing(self):
        self.assertEqual(paste(self.data), "")
        self.time += 5
        self.focus = True
        self.assertEqual(paste(self.data), "")

    def test_nothing_once_time_is_up_even_without_a_timer(self):
        self.time += CLEAR_SECONDS
        self.assertEqual(paste(self.data), "")

    def test_nothing_once_withdrawn(self):
        self.time += 1
        self.data.withdraw()
        self.assertEqual(paste(self.data), "")

    def test_history_tools_are_asked_not_to_keep_it(self):
        self.assertEqual(bytes(self.data.data("x-kde-passwordManagerHint")), b"secret")
        self.assertTrue(self.data.hasText())


class Copying(Clock):
    def setUp(self):
        super().setUp()
        self.clip = SecretClipboard()
        self.addCleanup(self.clip.withdraw)
        self.seen = []
        self.clip.remaining.connect(self.seen.append)

    def pasted(self):
        return paste(QApplication.clipboard().mimeData())

    def test_counts_down_and_withdraws(self):
        self.clip.copy(SECRET)
        self.time += 5
        self.clip._tick()
        self.assertEqual(self.pasted(), SECRET)
        self.time += 15
        self.clip._tick()
        self.assertEqual(self.pasted(), "")
        self.assertEqual(self.seen, [20, 15, 0])
        self.assertFalse(self.clip._timer.isActive())

    def test_a_new_copy_starts_the_time_again_and_withdraws_the_old_one(self):
        self.clip.copy("FAKE-old")
        old = self.clip._data
        assert old is not None
        self.time += 15
        self.clip.copy("FAKE-new")
        self.assertEqual(old._text, "")
        self.time += 15
        self.clip._tick()
        self.assertEqual(self.pasted(), "FAKE-new")

    def test_withdraws_on_exit(self):
        self.clip.copy(SECRET)
        self.time += 1
        app.aboutToQuit.emit()
        self.assertEqual(self.pasted(), "")

    def test_text_copied_elsewhere_since_is_left_alone(self):
        self.clip.copy(SECRET)
        other = QMimeData()
        other.setText("theirs")
        QApplication.clipboard().setMimeData(other)
        self.clip.withdraw()
        self.assertEqual(QApplication.clipboard().text(), "theirs")
