"""The main window: its menu bar, and moving between its screens.

A QMainWindow, as in Crenel, and not a QDialog as in Postit: Escape closes a QDialog,
which here could throw away edits.
"""

from __future__ import annotations

from contextlib import nullcontext

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QCloseEvent
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from windowchrome import apply_frame, apply_menus, close_markdown_windows

from . import APP_NAME, UI_POINT_SIZE, hardening, messages, store
from .clipboard import SecretClipboard
from .config import Settings, load_settings, save_settings
from .edit_page import EditPage
from .entries import Entry, maybe_escaped, parse
from .gpg import GpgError, WrongPassword
from .help import show_user_guide
from .idle import IdleWatch
from .search_page import SearchPage
from .settings_dialog import SettingsDialog
from .unlock_page import UnlockPage

WIDTH = 760
HEIGHT = 520


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        # Set here so every label, field and list inherits it.
        font = self.font()
        font.setPointSize(UI_POINT_SIZE)
        self.setFont(font)

        self._settings = settings
        self._clipboard = SecretClipboard(self)
        self._unlock_page = UnlockPage(settings.creds_file)
        self._unlock_page.unlocked.connect(self._unlocked)
        self._search_page = SearchPage(self._clipboard)
        self._search_page.edit_requested.connect(self._start_editing)
        self._edit_page = EditPage(self._clipboard)
        self._edit_page.finished.connect(self._finish_editing)
        self._unlock_page.edits_unlocked.connect(self._return_to_edits)
        self._edit_lock = store.EditLock()
        # The master password, kept from unlocking until locking, because saving needs it.
        # It gives away little more than the unlocked entries do, which are kept as long.
        self._password = ""
        self._settings_open = False
        self._idle = IdleWatch(self)
        self._idle.idle.connect(self._went_idle)

        self._screens = QStackedWidget()
        self._screens.addWidget(self._unlock_page)
        self._screens.addWidget(self._search_page)
        self._screens.addWidget(self._edit_page)
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)
        layout.addWidget(self._screens)

        self._build_menus()
        # The title bar and menu bar are inside the window, so they are added to the
        # height.
        frame = apply_frame(self)
        bars = frame.title_bar.height() + self.menuBar().sizeHint().height()
        self.resize(WIDTH, HEIGHT + bars)
        self._unlock_page.refresh()

    # -- menus -------------------------------------------------------------

    def _build_menus(self) -> None:
        bar = self.menuBar()
        apply_menus(bar, point_size=UI_POINT_SIZE)

        file_menu = bar.addMenu("&File")
        exit_action = QAction("E&xit", self)
        # The same as the title bar's close button, so it asks about unsaved changes.
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        options = bar.addMenu("&Options")
        settings_action = QAction("&Settings", self)
        settings_action.triggered.connect(self._open_settings)
        options.addAction(settings_action)
        guide_action = QAction("&User Guide", self)
        guide_action.triggered.connect(lambda: show_user_guide(self))
        options.addAction(guide_action)

    # -- locking -----------------------------------------------------------

    def lock(self) -> None:
        """Drop everything decrypted and go back to the Unlock screen.

        Unsaved edits are the exception. They and the master password stay in memory,
        out of sight, until the right password brings them back.

        Only the idle lock does this. There is no button for it, because the user closes
        the app instead, which drops everything too.
        """
        self._close_dialogs()
        self._password = ""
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
        # Locking closes every dialog. Settings opened from the Unlock screen can stay,
        # because everything is locked already.
        if not (self._settings_open and self._locked()):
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

    def _return_to_edits(self, password: str) -> None:
        self._password = password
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
            self._password = ""
            self._edit_page.close_editor()
            self._edit_lock.release()
            close_markdown_windows()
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
        if not self._confirm_editing():
            self._edit_lock.release()
            return
        problem = self._open_editor()
        if problem:
            self._edit_lock.release()
            messages.warning(self, f"Can't edit — {APP_NAME}", problem)
            return
        self._screens.setCurrentWidget(self._edit_page)
        # Only now, because scrolling to it needs the editor at its real size.
        entry = self._search_page.selected()
        if entry is not None and entry.service:
            self._edit_page.find_service(entry.service, entry.line)

    def _confirm_editing(self) -> bool:
        """One last chance after a click on Edit by mistake, perhaps while the screen is
        being shared. So No is the default, and a stray Enter shows nothing."""
        answer = messages.warning(
            self,
            f"Edit credentials — {APP_NAME}",
            "Display and Edit All Passwords now?",
            messages.Button.Yes | messages.Button.No,
            messages.Button.No,
        )
        # Anything else, such as the box being closed by the idle lock, means no.
        return answer == messages.Button.Yes

    def _open_editor(self) -> str:
        """Load the file into the editor. What went wrong, or "" if nothing did.

        It is read again, because it may have changed since it was unlocked.
        """
        path = self._settings.creds_file
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            loaded = store.load(path, self._password)
        except WrongPassword:
            return (
                "The credential file has been replaced by one with a different master "
                f"password. Close {APP_NAME} and open it again, then use that password."
            )
        except (GpgError, store.StoreError) as exc:
            return str(exc)
        finally:
            QApplication.restoreOverrideCursor()
        if not self._edit_page.open(path, loaded, self._password):
            return (
                "The file contains characters that the editor would change, so it has not "
                "been opened for editing. Nothing was changed."
            )
        return ""

    def _finish_editing(self, text: str, note: str) -> None:
        self._edit_lock.release()
        self._screens.setCurrentWidget(self._search_page)
        self._search_page.load(parse(text))
        if note:
            self._search_page.show_status(note)

    # -- unlocking ---------------------------------------------------------

    def _unlocked(self, text: str, password: str) -> None:
        self._password = password
        parsed = parse(text)
        self._screens.setCurrentWidget(self._search_page)
        self._search_page.load(parsed)
        if not self._settings.quoting_checked:
            self._check_quoting(maybe_escaped(parsed.entries))

    def _check_quoting(self, found: list[Entry]) -> None:
        """Once for the chosen credential file, list the entries that might copy wrongly because
        they were written with quoting that isn't part of the password."""
        if found:
            messages.listing(
                self,
                f"Check these entries — {APP_NAME}",
                "Usernames and passwords are copied exactly as written in the file. The "
                "ones for these services contain a backslash, a quote or repeated spaces. "
                "Please check that those characters really belong there. This list isn't "
                "shown again unless you switch to another file.",
                [entry.name for entry in found],
            )
            # Closed by the idle lock, so nobody was there to read it.
            if self._locked():
                return
        self._settings = self._settings._replace(quoting_checked=True)
        # Another file may have been chosen for the next start. Saving would undo that.
        if load_settings()[0].creds_file != self._settings.creds_file:
            return
        try:
            save_settings(self._settings)
        except OSError:
            # Nothing is lost: the list is simply shown again next time.
            pass

    def _open_settings(self) -> None:
        """Always available, but a file that is in use stays in use.

        While a file is unlocked, or unsaved edits wait behind the Unlock screen, the
        choice is only saved, for the next start. Otherwise it applies at once.

        The memory protection is only lifted if no password has been typed yet.

        After that, what was unlocked can still be in memory, even though the app has
        dropped it: Python and Qt don't erase what they free. A program could then read
        it, and a crash would hand all of it to Ubuntu's crash reporter, which saves it
        to disk.
        """
        in_use = not self._locked() or self._edit_page.is_open()
        # Only when it is showing, because refreshing also takes the focus.
        if self._locked():
            # Empties the password field, in case something was typed there already.
            self._unlock_page.refresh()
        self._settings_open = True
        try:
            lift = not self._unlock_page.password_seen
            with hardening.memory_readable() if lift else nullcontext():
                settings, error = load_settings()
                dialog = SettingsDialog(
                    settings, error, desktop_chooser=lift, in_use=in_use, parent=self
                )
                accepted = dialog.exec() == SettingsDialog.DialogCode.Accepted
                if accepted and not in_use:
                    self._settings = dialog.settings()
        finally:
            self._settings_open = False
        if self._locked():
            self._unlock_page.refresh(self._settings.creds_file)
