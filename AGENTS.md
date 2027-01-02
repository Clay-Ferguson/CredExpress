# Notes to AI Agents

## What this is

CredExpress is a PyQt6 desktop password manager for one user on Linux. All credentials live in one GPG-encrypted text file, which the user chooses. It can have any name that ends with `.gpg`, so never hard-code one. The app finds an entry and copies its password without showing it, and it edits the file as plain text.

**The central idea: decrypted text exists only in the app's own memory.** It is never a file, not even a temporary one, and it is never handed to another program except `gpg`. Judge every change against that.

There is one window with three screens (Unlock, Search, Edit). It follows the sibling app `../Postit` in structure, styling and packaging, and shares the `../windowchrome` library with it. The menu bar and the User Guide window follow `../Crenel`.

The modules are heavily commented, and the comments record *why*. Many lines that look like needless complication were put there after a test showed the simple version leaking a password. Read the comments at a site, and [Security rules](#security-rules) below, before "simplifying" anything. See `docs/DEVELOPER_GUIDE.md` for the file format, the saving steps and packaging, and `docs/USER_GUIDE.md` for end-user documentation. `README.md` is for end users too, and its only technical part is the Architecture section at the end, so technical detail goes in the Developer Guide.

## Rules for working here

- **Never open the user's real credentials,** and don't look for the real file. `~/.config/credexpress/credexpress-config.yaml` may point at it. Use fake data in a temporary folder, with `HOME` and `GNUPGHOME` pointing at temporary folders too. The test suite does this by itself.
- **The app and its docs must keep saying that real credentials are only for the installed package.** The installed files belong to root. This checkout can be changed by anything running as the user, and by anything in a VM that shares the folder, which would then control the program that takes the master password.
- **Add no dependency without asking the user first.** The set is PyQt6, PyYAML, windowchrome and the `gpg` program. A new one would also need a Debian package, and an entry in `Depends:` in `packaging/build-deb.sh`.
- **Don't use git,** and don't commit or offer to. Only the human developer does that.
- `sudo` is never used by the app. Only installing the package needs it, and the user runs that.

## Running

```bash
./start.sh
./test.sh      # or ./test.sh tests.test_store
./lint.sh
```

`start.sh` runs through `uv`; `pyproject.toml` sets `package = false`, so there is no install step and edits are live. Both `./test.sh` and `./lint.sh` must stay clean, and a security fix gets a test that fails without it.

The code has to run on two versions of everything: Python 3.12 and PyQt6 6.11 from `uv.lock` here, and the distribution's own when installed (Python 3.14 and PyQt6 6.10 on Ubuntu 26.04).

## Layout

The app is in `credexpress/`. The modules marked "no Qt" must stay free of Qt imports, so that they can be tested without a display.

- `gpg.py` (no Qt): runs `/usr/bin/gpg`, always by that path. `decrypt()`, `encrypt()`, and one exception per outcome.
- `entries.py` (no Qt): `parse()` turns the text into entries and the numbers of unreadable lines. `Entry` hides its password when printed.
- `store.py` (no Qt): `load()`, `create()`, `save()` with its backup, and `EditLock`, which allows one editor at a time. The kernel drops that lock when the process ends, so a crash can't leave it stuck.
- `config.py` (no Qt): the YAML config. `problem()` is the single validity rule, shared by the startup check and the Settings dialog's Save button. `use_file()` saves the file named on the command line. Never holds a secret.
- `hardening.py` (no Qt): core dumps, memory access, the accessibility service, and whether other programs can attach.
- `clipboard.py`: `SecretText`, which answers each paste request itself, and `SecretClipboard`, which counts down and withdraws it.
- `input_method.py`: what fields tell the desktop's input method, which is nothing.
- `idle.py`: `IdleWatch`, 5 minutes without input to the app.
- `main_window.py`: the window, its menu bar (`_build_menus()`), moving between screens, locking, and opening Settings.
- `help.py`: the User Guide window, which shows `docs/USER_GUIDE.md`.
- `unlock_page.py`, `search_page.py`, `edit_page.py`: the screens.
- `editor.py`: `SecretEdit` (the text area) and `FindField`.
- `password_dialog.py`: `password_field()`, which every password field must be made with, and `NewPasswordDialog`.
- `settings_dialog.py`, `messages.py`, `style.py`: as in Postit.
- `__main__.py`: the command line, then startup, in an order that matters (rule 4), and the exception hooks.

Elsewhere: `tests/`, `packaging/` (`build-deb.sh`, the `.desktop` template, `icons/`), and `docs/`, which the app reads at run time, so the package ships it. `decrypt.sh` is a stand-alone emergency viewer that the user keeps with their backups, so it must not depend on anything else here. It isn't in the package. It uses pipes, which rule 3 forbids in the app, because bash has nothing better. Tool settings live in `ruff.toml` and `pyrightconfig.json`, so `pyproject.toml` stays the runtime dependency list.

## Security rules

**Secrets** means the master password, the decrypted text, and any password from it. "Tested" means that the failure described was actually seen, on Ubuntu 26.04 with GNOME 50.1 on Wayland and gpg 2.4.8.

1. **Secrets never go into a file, a command line, an environment variable, a log, stdout or stderr.** When the app is started from its icon, stderr can end up in the system journal on disk.

2. **Error reports never contain an exception's message.** A message can quote the data that caused it. `describe()` in `__main__.py` gives only the type, file names and line numbers. Where an exception is replaced by a safe one, it is raised `from None`, because the original may hold the decrypted text.
   - **Nothing may escape from `_report_unhandled()`.** If the error box itself fails, Python prints the original exception, message included (tested).
   - **Python keeps the last unhandled exception,** and with it every variable of the functions that failed. After an error while unlocking, the master password and the text were still there after locking (tested). So `_forget_exception()` drops it.

3. **All of `gpg`'s channels are sockets, never pipes,** and that includes stdin and stdout. Any program of the same user can open another program's pipes as `/proc/<pid>/fd/<n>`. The app is protected against that, but `gpg` can't be. With pipes, a small script read the master password at every unlock (tested). Linux doesn't let sockets be opened that way. So no `subprocess.run(input=…)`, `capture_output` or `PIPE` here.

4. **The app's memory is closed to other programs,** with `prctl(PR_SET_DUMPABLE, 0)`. This also stops crashes from being saved: `RLIMIT_CORE` is set to 0 too, but Linux ignores it where crashes are piped to a program, as on Ubuntu (tested).
   - While it is on, the desktop portal refuses requests from the app (tested), and the portal provides GNOME's folder chooser. So `main()` turns it on after `QApplication` exists and startup Settings is done, and before the first password prompt.
   - Settings lifts it while open, **but only if no password has been typed since the app started** (`UnlockPage.password_seen`). Python and Qt don't erase what they free: the whole decrypted text was still in memory after locking, and a crash with Settings open passed it to Ubuntu's crash reporter (tested). After that point, Settings uses Qt's own folder chooser instead.
   - `gpg` can't be protected this way, and any of the user's programs can crash it while its memory holds the master password and the text (tested). Ubuntu's crash reporter, apport, would save that where the user's programs can read it. **What stops this is the package's entry in `/etc/apport/report-ignore/`,** which only root can change. It has to be readable by everyone, because apport reads it as the user. It does nothing for other crash reporters.
   - `disable_core_dumps()` also empties `/proc/self/coredump_filter`, which `gpg` inherits. That is only for accidental crashes and for running from the checkout, because any of the user's programs can set it back on a running `gpg` (tested). Setting `RLIMIT_CORE` to 1, which makes Linux skip crash reporters, doesn't work either, because `gpg` sets it to 0 itself (tested).
   - **`gpg`, and the app before the protection is on, depend on `kernel.yama.ptrace_scope`** being 1 or higher, as on Ubuntu. At 0, any of the user's programs can read the master password from `gpg`, and one that opened the app's memory at startup can still read and change it afterwards (tested, by exempting test processes). A missing file means the same as 0. The Unlock screen warns about both (`programs_can_attach()`), and checks again whenever it refreshes.

5. **The app stays off the accessibility service.** `AT_SPI_BUS_ADDRESS` is set to an address that doesn't exist, before `QApplication`. Otherwise any of the user's programs can turn that service on and read every password in the open editor (tested). The cost is that screen readers can't read the app. The user knows this.

6. **Fields that hold secrets tell the input method nothing.** Qt otherwise sends the focused field's contents to GNOME Shell and IBus: the whole master password, and the editor's current line (tested). `ImhSensitiveData` doesn't prevent it. So `password_field()`, `SecretEdit` and `FindField` override `inputMethodQuery()` with the answers in `input_method.py`. Any new field that can hold a secret needs the same.

7. **Never put a secret on the clipboard as ordinary text, and don't rely on `clear()`.** GNOME saves its own copy the moment something is copied. When the app then clears the clipboard, quits or crashes, GNOME offers that copy again, so clearing brings the password *back*. Setting empty text fails the same way (tested). `SecretText` keeps the text in the app and answers each request:
   - Nothing while any window of the app has focus, or in the first half second. That is when GNOME asks for its copy, so the copy it saves is empty. A real paste happens after focus has moved.
   - The text until 20 seconds after copying, then nothing. Withdrawing only drops the app's own text and never touches the clipboard, so it can't wipe something copied elsewhere.
   - Don't base anything on `ownsClipboard()`. It stayed true after another app had copied something (tested).

8. **`gpg` must not remember the master password.** `--no-symkey-cache` stops it from handing the password to `gpg-agent`, which outlives the app. `S2K_COUNT` must always be given, because without it `gpg` starts `gpg-agent` to ask for one.

9. **Success from `gpg` needs both exit code 0 and `DECRYPTION_OKAY`.** For an altered file, `gpg` writes the decrypted text to stdout and fails afterwards, so output alone proves nothing. For a file that was packed but never encrypted, it exits with 0 (both tested).

10. **The installed launcher turns swap off** for the app with `systemd-run … MemorySwapMax=0`, and still starts where that isn't possible. It runs `python3 -I`, so that nothing in the user's environment or home folder can replace a module. That doesn't cover `LD_PRELOAD`, which the system's loader obeys before Python starts (tested).

11. **The clocks use `CLOCK_BOOTTIME`,** which keeps counting while the computer sleeps. The idle lock checks the time *before* counting an event as activity. Otherwise the key press that wakes the computer would restart the clock.

12. No network access, notifications, recent-file lists or saved searches.

Known limits, which the docs state and should go on stating: root can read the memory; the desktop sees every key typed; a program running as the user can imitate the app, or load code into it with `LD_PRELOAD`; Python can't reliably erase memory; hibernation writes memory to disk; clipboard history tools and some apps keep what was pasted; screen readers don't work.

## Never losing or changing a password

- **Plain `gpg -d` must always open what the app writes,** and the app must open files made with plain `gpg -c`.
- **What is copied is exactly what is written.** No quoting, no escaping, and only spaces and tabs are trimmed. `strip()` and `splitlines()` are deliberately not used in `entries.py`, because they also act on characters that can be part of a password.
- **Never use `toPlainText()` on the editor.** It turns non-breaking spaces into ordinary ones. `SecretEdit.text()` uses `toRawText()`. After loading, the text is read back and compared, and the file isn't opened for editing if it differs.
- **Line endings are the only thing ever changed in the text.** CRLF and a lone CR both become LF, because the editor can't hold a CR (tested). Anything that isn't valid UTF-8 is refused, not repaired.
- **The order of steps in `store.save()` matters.** Compare with the file on disk, encrypt, decrypt again and compare, write a temporary file (encrypted, mode 0600), back up, compare with the disk again, replace. A failure at any point leaves the original in place. Unlike Postit's notes, this must stay atomic.
- **Backups are never overwritten or deleted,** and permissions are never changed on anything the app didn't create.
- **In the editor, pasting the app's own copy bypasses the clipboard rules** (`inside_text()`), and keeps working after 20 seconds. Outside requests are refused while the editor has focus, so text that was cut would otherwise be lost.
- **Text can't be dragged out of the editor.** Qt deletes dragged text once it is dropped, even if the other app was given nothing.
- **Locking with unsaved edits keeps them,** along with the master password, in a document that is taken out of the widget. Everything else is dropped.

## Things that will bite you

- **Read `../windowchrome/README.md` §13 (frames) and §9 (scroll bars) before touching either.** Every window goes through `apply_frame()` once, before it is first shown. The User Guide is the exception: `show_markdown(..., shared_look=True)` frames it, and sets its scroll bars and text sizes too. Never call `setContentsMargins()` on a framed window, only on its layout. Use the default `FrameColors()`. Message boxes go through `messages.py`, never the static `QMessageBox` functions, which can't be framed.
- **The main window is a `QMainWindow`,** not a `QDialog` as in Postit. Escape closes a `QDialog`, which here could throw away edits.
- **The button look is windowchrome's** (`../windowchrome/README.md` §16). `style.py` holds it at the app's text size: `BUTTON_STYLE`, and `PRIMARY_BUTTON_STYLE` for a window's main action (Save, Create, Unlock). Never write a button stylesheet here. `messages.py` styles every message box, and a box built by hand calls `apply_buttons(box)` itself.
- **The text field look is windowchrome's** (`../windowchrome/README.md` §15). Single-line fields get it from `style.style_fields()`, which also sets the text size. `SecretEdit` uses `text_field_style()`, which fills a multi-line field a little darker; the lists use the same `text_area_background()`. Never write a field stylesheet here.
- **Every dialog's background is windowchrome's** (`../windowchrome/README.md` §18). `apply_frame()` sets it, so never color a dialog here. The palette's `Base` is the same color on a dark theme, so a text pane in a dialog needs the text field look even if it is read-only.
- **Call `setDefault(True)` on a dialog's button only after the button is inside the dialog.** Any earlier and Qt forgets it, and makes the first button the default. On GNOME that is Cancel, so Enter cancelled the dialog. The offscreen platform orders buttons differently and hides this, which is why `tests/test_dialogs.py` asks for GNOME's order.
- **Don't set `applicationDisplayName`.** Qt appends it to every window title that isn't exactly it. Each window spells out its own title.
- **`setDesktopFileName("credexpress")` ties the window to `credexpress.desktop`.** Renaming either one breaks the icon in the dock.
- **Empty a password field with `setText("")`,** not `clear()`, which keeps the old text in the undo history. `take_text()` does this.
- **A markdown link in `docs/` must not lead outside that folder.** The package ships all of `docs/` but not `README.md` or `AGENTS.md`, and `build-deb.sh` stops at a link to a file that isn't there.
- **Every picture in `docs/USER_GUIDE.md` needs a description between its brackets.** Qt silently leaves out one written as `![](…)`. `tests/test_menus.py` checks this, and that every link leads somewhere.
- **A test that opens a dialog nobody answers would wait for ever.** `tests/__init__.py` prints where it is and gives up after 60 seconds. A test that opens the editor has to release its edit lock, or the next one meets a real "being edited in another window" box.

## Deliberate behavior

- **Passwords are never shown in Search,** and a line that can't be read is reported by number only, since the line may contain a password.
- **Edit asks "Display and Edit All Passwords now?" first,** because the editor shows everything, and the user may be sharing their screen and have clicked it by mistake. No is the default, so a stray Enter shows nothing.
- **Edit doesn't ask for the master password.** The user decided this. `MainWindow._password` keeps it from unlocking until locking or closing, which gives away little more than the unlocked entries, kept as long. While unsaved edits are locked away, only `EditPage` has it.
- **Edit searches for the entry selected in the list** (`EditPage.find_service()`), from that entry's line, so that it finds that one and not an earlier one with a similar name. The list always selects its first row, so without a click that is the one. The focus goes to Find, not the text, where the match is selected and a stray key would replace it.
- **Settings can always be opened.** While a file is unlocked, or unsaved edits are waiting behind the Unlock screen, a different file is only saved, and takes effect at the next start. The dialog says so. Otherwise it applies at once. So the config file can name another file than the one in use, and nothing may write the running one back over it (`_check_quoting()`). The idle lock closes Settings, except on the Unlock screen, where everything is locked already.
- **The User Guide is an ordinary window that stays open when the app locks,** because it holds nothing secret. It closes with the main window.
- **There is no Lock button.** The user decided this, because closing the app does the same job. Locking happens only after 5 minutes without input (`idle.py`), and has to stay: it covers forgetting to close the app, and it keeps unsaved edits.
- **Locking leaves a copied password alone,** which by then has long been withdrawn. Closing withdraws it at once.
- **A file on the command line is saved in the config, for good,** before anything else reads it (`read_command_line()`). The user decided this, so that the config only ever knows one file. One that `problem()` refuses ends the app with a message, and the config stays as it was. `start.sh` makes the path absolute, because `uv run --directory` changes the current folder.
- **A credential file that doesn't exist yet is accepted,** in Settings and on the command line, because the Unlock screen offers to create it. Its folder has to exist.
- **An unencrypted copy beside the file (`creds.md` for `creds.md.gpg`) is named in a warning,** but never read or deleted.
- **A loose `ptrace_scope` is only warned about,** on the Unlock screen. The app doesn't refuse to run, because the user may have a reason for the setting, and needs root to change it.
- **The list of entries that may contain stray quoting is shown once,** and recorded as `quoting_checked`. Switching files resets that, since the config only knows the current one.
- **The folder of the credential file is never created on demand.** A missing one is more likely a typo.

Not in this version: changing the master password, deleting old backups, generating passwords, importing or syncing, and locking when the desktop locks.

## Repeating the security check

Do this after any change to `gpg.py`, `clipboard.py`, `hardening.py`, `input_method.py`, the editor or the launcher. The tests can't see what the desktop does. Use fake data with passwords that are easy to search for.

| Check | How | Expected |
|---|---|---|
| Command lines | `strace -f -e trace=execve` through unlock, copy, edit and save | No secret in any argument or variable |
| Files | `strace -f -e trace=openat,rename`, then search the files' contents | Only encrypted files, the config and the empty lock file |
| Everything sent | `strace -f -yy -s 300000 -e trace=write,sendto,sendmsg` | Secrets go only to `gpg`'s sockets, and to an app being pasted into |
| Clipboard | Copy, then wait 20 seconds, close, quit and kill, pasting into a GTK app each time | Nothing to paste |
| Spying on `gpg` | From another process, open `/proc/<gpg pid>/fd/*` during an unlock | "No such device or address" |
| Memory | Read `/proc/<pid>/environ` as the same user, on each screen | "Permission denied", except in Settings before any password was typed |
| Crash | `kill -SEGV` while editing, and with Settings open after an unlock | Nothing readable left, nothing new in `/var/crash` |
| Crash of `gpg` | With the package installed, `kill -ABRT` a `/usr/bin/gpg` that holds fake data. Not `-SEGV`, which `gpg` catches | Nothing new in `/var/crash`, and `/var/log/apport.log` says it was ignored |
| Password remembered | After quitting, `gpg --batch --pinentry-mode cancel -d` on the file | Fails |
| Swap | The installed app's `memory.swap.max`, in its cgroup | `0` |
| Permissions | After saving | The credential file and backups 0600, a new `bak/` 0700 |

- **`strace` can't read a protected process.** It shows every argument as an address, so a search for secrets finds nothing and the check seems to pass. Add `-e inject=prctl:retval=0`, which leaves the protection off.
- **Search for UTF-16 as well as UTF-8.** Qt holds text as UTF-16.
- **Have a control.** Before believing that a spy or a search finds nothing, show that it finds something where it should.
- **Clipboard and input-method checks need a real GNOME session.** An isolated one works: `gnome-shell --headless --wayland --no-x11 --virtual-monitor 1280x800` inside `dbus-run-session`, with its own `HOME` and `XDG_RUNTIME_DIR`, and with `DBUS_SYSTEM_BUS_ADDRESS` pointing at the private bus so that it doesn't talk to the real system.
