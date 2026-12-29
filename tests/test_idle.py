import unittest
from unittest import mock

from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QInputMethodEvent, QKeyEvent
from PyQt6.QtWidgets import QApplication

from credexpress import idle
from credexpress.idle import IDLE_SECONDS, IdleWatch

app = QApplication.instance() or QApplication([])


def key():
    return QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier, "a")


class Idle(unittest.TestCase):
    def setUp(self):
        self.time, self.fired = 1000.0, 0
        patch = mock.patch.object(idle, "now", lambda: self.time)
        patch.start()
        self.addCleanup(patch.stop)
        self.watch = IdleWatch()
        self.addCleanup(self.watch.deleteLater)
        self.watch.idle.connect(self.fire)

    def fire(self):
        self.fired += 1

    def test_fires_after_five_minutes(self):
        self.assertEqual(IDLE_SECONDS, 300)
        self.time += 299
        self.watch._check()
        self.assertEqual(self.fired, 0)
        self.time += 1
        self.watch._check()
        self.watch._check()
        self.assertEqual(self.fired, 1)

    def test_input_starts_the_time_again(self):
        for event in (key(), QInputMethodEvent("a", [])):
            self.time += 200
            self.assertFalse(self.watch.eventFilter(QObject(), event))
        self.time += 200
        self.watch._check()
        self.assertEqual(self.fired, 0)

    def test_other_events_do_not_count_as_input(self):
        self.time += 200
        self.watch.eventFilter(QObject(), QEvent(QEvent.Type.Paint))
        self.watch.eventFilter(QObject(), QInputMethodEvent())
        self.time += 100
        self.watch._check()
        self.assertEqual(self.fired, 1)

    def test_the_key_that_wakes_the_computer_locks_and_goes_nowhere(self):
        self.time += 8 * 3600
        self.assertTrue(self.watch.eventFilter(QObject(), key()))
        self.assertEqual(self.fired, 1)
        self.assertFalse(self.watch.eventFilter(QObject(), key()))
