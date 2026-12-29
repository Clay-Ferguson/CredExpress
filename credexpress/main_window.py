"""The main window, and moving between its screens.

A plain QWidget and not a QDialog, unlike Postit's: Escape closes a QDialog, which
here could throw away edits.
"""

from __future__ import annotations

from contextlib import nullcontext

from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QApplication, QDialog, QStackedWidget, QVBoxLayout, QWidget
from windowchrome import apply_frame

from . import APP_NAME, UI_POINT_SIZE, hardening, messages, store
from .clipboard import SecretClipboard
from .config import Settings, load_settings, save_settings
from .edit_page import EditPage
from .entries import Entry, maybe_escaped, parse
from .idle import IdleWatch
from .password_dialog import OpenEditorDialog
from .search_page import SearchPage
from .settings_dialog import SettingsDialog
from .unlock_page import UnlockPage

WIDTH = 760
HEIGHT = 520


class MainWindow(QWidget):
    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        # Set here so every label, field and list inherits it.
        font = self.font()
        font.setPointSize(UI_POINT_SIZE)
        self.setFont(font)

        self._settings = settings
        self._clipboard = SecretClipboard(self)
        self._unlock_page = UnlockPage(settings.data_dir)
        self._unlock_page.unlocked.connect(self._unlocked)
        self._unlock_page.settings_requested.connect(self._open_settings)
        self._search_page = SearchPage(self._clipboard)
        self._search_page.lock_requested.connect(self.lock)
        self._search_page.edit_requested.connect(self._start_editing)
        self._edit_page = EditPage(self._clipboard)
        self._edit_page.finished.connect(self._finish_editing)
        self._unlock_page.edits_unlocked.connect(self._return_to_edits)
        self._edit_lock = store.EditLock()
        self._settings_open = False
        self._idle = IdleWatch(self)
        self._idle.idle.connect(self._went_idle)

        self._screens = QStackedWidget()
        self._screens.addWidget(self._unlock_page)
        self._screens.addWidget(self._search_page)
        self._screens.addWidget(self._edit_page)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)
        layout.addWidget(self._screens)

        # The title bar is inside the window, so it is added to the height.
        frame = apply_frame(self)
        self.resize(WIDTH, HEIGHT + frame.title_bar.height())
        self._unlock_page.refresh()

    # -- locking -----------------------------------------------------------

    def lock(self) -> None:
        """Drop everything decrypted and go back to the Unlock screen.

        Unsaved edits are the exception. They and the master password stay in memory,
        out of sight, until the right password brings them back.
        """
        self._close_dialogs()
        self._search_page.clear()
        if self._edit_page.has_changes():
            self._edit_page.put_away()
            self._unlock_page.wait_for_edits(self._edit_page.password_matches)
        elif self._edit_page.is_open():
            self._edit_page.close_editor()
            self._edit_lock.release()
        self._screens.setCurrentWidget(self._unlock_page)
        self._unlock_page.refresh()

    def _went_idle(self) -> None:
        # Settings is only open while nothing is loaded, so there is nothing to lock.
        if not self._settings_open:
            self.lock()

    def _close_dialogs(self) -> None:
        """Close whatever is open on top of the window, as if it had been cancelled."""
        # Bounded, so that something refusing to close can't hang the app.
        for _ in range(10):
            menu = QApplication.activePopupWidget()
            dialog = QApplication.activeModalWidget()
            if menu is not None:
                menu.close()
            elif isinstance(dialog, QDialog):
                dialog.reject()
            else:
                return

    def _locked(self) -> bool:
        return self._screens.currentWidget() is self._unlock_page

    def _return_to_edits(self) -> None:
        self._unlock_page.wait_for_edits(None)
        self._screens.setCurrentWidget(self._edit_page)
        self._edit_page.bring_back()

    def closeEvent(self, event: QCloseEvent | None) -> None:
        if event is None:
            return
        if self._locked() and self._edit_page.is_open():
            # Saving isn't offered, because whoever is asking hasn't given the password.
            answer = messages.question(
                self,
                f"Unsaved changes — {APP_NAME}",
                "There are unsaved changes behind this screen. To save them, cancel and "
                "unlock first. Close and lose them?",
                messages.Button.Discard | messages.Button.Cancel,
                messages.Button.Cancel,
            )
            leave = answer == messages.Button.Discard
        else:
            leave = self._edit_page.settle()
        if leave:
            self._edit_page.close_editor()
            self._edit_lock.release()
            event.accept()
        else:
            event.ignore()

    # -- editing -----------------------------------------------------------

    def _start_editing(self) -> None:
        try:
            self._edit_lock.acquire()
        except store.StoreError as exc:
            messages.warning(self, f"Can't edit — {APP_NAME}", str(exc))
            return
        dialog = OpenEditorDialog(self._settings.data_dir, self)
        if dialog.exec() != OpenEditorDialog.DialogCode.Accepted:
            self._edit_lock.release()
            return
        if not self._edit_page.open(self._settings.data_dir, *dialog.take()):
            self._edit_lock.release()
            messages.warning(
                self,
                f"Can't edit — {APP_NAME}",
                "The file contains characters that the editor would change, so it has not "
                "been opened for editing. Nothing was changed.",
            )
            return
        self._screens.setCurrentWidget(self._edit_page)

    def _finish_editing(self, text: str, note: str) -> None:
        self._edit_lock.release()
        self._screens.setCurrentWidget(self._search_page)
        self._search_page.load(parse(text))
        if note:
            self._search_page.show_status(note)

    # -- unlocking ---------------------------------------------------------

    def _unlocked(self, text: str) -> None:
        parsed = parse(text)
        self._screens.setCurrentWidget(self._search_page)
        self._search_page.load(parsed)
        if not self._settings.quoting_checked:
            self._check_quoting(maybe_escaped(parsed.entries))

    def _check_quoting(self, found: list[Entry]) -> None:
        """Once per credential file, list the entries that might copy wrongly because
        they were written with quoting that isn't part of the password."""
        if found:
            messages.listing(
                self,
                f"Check these entries — {APP_NAME}",
                "Usernames and passwords are copied exactly as written in the file. The "
                "ones for these services contain a backslash, a quote or repeated spaces. "
                "Please check that those characters really belong there. This list is "
                "shown only once.",
                [entry.name for entry in found],
            )
            # Closed by the idle lock, so nobody was there to read it.
            if self._locked():
                return
        self._settings = self._settings._replace(quoting_checked=True)
        try:
            save_settings(self._settings)
        except OSError:
            # Nothing is lost: the list is simply shown again next time.
            pass

    def _open_settings(self) -> None:
        """The memory protection is only lifted if no password has been typed yet.

        After that, what was unlocked can still be in memory, even though the app has
        dropped it: Python and Qt don't erase what they free. A program could then read
        it, and a crash would hand all of it to Ubuntu's crash reporter, which saves it
        to disk.
        """
        # Empties the password field, in case something was typed there already.
        self._unlock_page.refresh()
        self._settings_open = True
        try:
            lift = not self._unlock_page.password_seen
            with hardening.memory_readable() if lift else nullcontext():
                settings, error = load_settings()
                dialog = SettingsDialog(settings, error, desktop_chooser=lift, parent=self)
                if dialog.exec() == SettingsDialog.DialogCode.Accepted:
                    self._settings = dialog.settings()
        finally:
            self._settings_open = False
        self._unlock_page.refresh(self._settings.data_dir)
