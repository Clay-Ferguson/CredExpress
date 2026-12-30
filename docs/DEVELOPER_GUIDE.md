# CredExpress Developer Guide

This guide is for people who want to work on CredExpress: run it from source, change it, test it and package it. For what the app does, see `README.md` at the top of the project. For how to use it, see the [User Guide](USER_GUIDE.md).

- [The central idea](#the-central-idea)
- [Getting started](#getting-started)
- [Project layout](#project-layout)
- [How the app fits together](#how-the-app-fits-together)
- [The credential file](#the-credential-file)
- [Calling gpg](#calling-gpg)
- [Saving](#saving)
- [Settings](#settings)
- [Security design](#security-design)
- [Tests and static checks](#tests-and-static-checks)
- [Packaging](#packaging)
- [The emergency viewer](#the-emergency-viewer)
- [Rules for changes](#rules-for-changes)

## The central idea

**Decrypted text exists only in the app's own memory.** It is never written to a file, not even a temporary one, and the only program it is handed to is `gpg`. Every change is judged against that.

Many lines that look like needless complication are there because a test showed the simple version leaking a password. The comments in the code record why, so read them before simplifying anything. `AGENTS.md`, at the top of the project, holds the complete list of security rules, with what was tested for each one. It is written for AI agents, but it is worth reading for anyone about to change security-related code.

## Getting started

### Use fake data only

> **Never use your real credentials with the project folder.** Anything running as you, or in a virtual machine that shares the folder, could alter the program that takes your master password. The installed package's files belong to root, so other programs you run can't change them. `./start.sh` is for development, with fake data.

### What you need

- Linux, with `gpg` at `/usr/bin/gpg`
- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)
- The `windowchrome` project, checked out beside this one (see below)

`uv` creates and refreshes the virtualenv from `pyproject.toml` on every run. There is no install step, and edits to the code take effect at the next start.

### The `windowchrome` sibling project

The title bar, window border, wide scroll bar, menu styling and User Guide viewer come from **[windowchrome](https://github.com/Clay-Ferguson/windowchrome)**, a small PyQt6 library shared by several apps. It is not on PyPI. `pyproject.toml` finds it by path, in a folder that must sit beside this one:

```
projects/
├── CredExpress/
└── windowchrome/          <- must be a sibling, and named this
```

If it is missing, `./start.sh` fails immediately with an unresolved path dependency. It is installed as *editable*, so a change made there also shows up here at the next start. Other apps use it too, so be careful with changes to it.

### Running, testing and checking

```bash
./start.sh     # run from the checkout, with fake data only
./test.sh      # the tests, or ./test.sh tests.test_store for one module
./lint.sh      # ruff, pyright and a syntax check of the shell scripts
```

`./start.sh` also accepts the path of a credential file, as the installed `credexpress` command does.

`./start.sh` reads the same `~/.config/credexpress` as the installed app. To keep them apart, give it a home folder of its own:

```bash
mkdir -p /tmp/cred-dev && UV_CACHE_DIR="$HOME/.cache/uv" HOME=/tmp/cred-dev ./start.sh
```

## Project layout

| Path | What it is |
|---|---|
| `credexpress/__main__.py` | Entry point: the command line, the startup settings check, memory protection, and error reports that never include data. |
| `credexpress/gpg.py` | Encrypting and decrypting, through the `gpg` program. No Qt. |
| `credexpress/entries.py` | Reading the text into entries. No Qt. |
| `credexpress/store.py` | Loading, creating, saving and backing up the file, and the lock that allows one editor at a time. No Qt. |
| `credexpress/config.py` | The config file and its one validity rule. No Qt. |
| `credexpress/hardening.py` | Core dumps, memory access and the accessibility service. No Qt. |
| `credexpress/clipboard.py` | Copying a password so that it can be taken back. |
| `credexpress/input_method.py` | Keeps field contents from the desktop's input method. |
| `credexpress/idle.py` | Notices 5 minutes without input. |
| `credexpress/main_window.py` | The window, its menu bar, moving between its screens, and locking. |
| `credexpress/help.py` | The User Guide window. |
| `credexpress/unlock_page.py`, `search_page.py`, `edit_page.py` | The three screens. |
| `credexpress/editor.py` | The text area and the Find field. |
| `credexpress/password_dialog.py`, `settings_dialog.py`, `messages.py` | The dialogs. |
| `credexpress/style.py` | The shared look: buttons, fields and colors. |
| `credexpress/data/` | The logo, used as the window icon and on the Unlock screen. |
| `tests/` | The tests. Fake data only, in temporary folders. |
| `docs/` | The User Guide with its screenshots, and this guide. The whole folder is shipped in the package, because the app shows the User Guide from there. |
| `packaging/` | `build-deb.sh`, the desktop entry template, and `icons/`. |
| `build.sh` | Runs `build-deb.sh`, then offers to `sudo apt install` the result. |
| `decrypt.sh` | Shows the credential file in a terminal, for emergencies. Not in the package. |
| `pyproject.toml`, `uv.lock` | The runtime dependencies, and nothing else. |
| `ruff.toml`, `pyrightconfig.json` | Settings for the static checks. |

The modules marked "No Qt" must stay free of Qt imports, so that they can be tested without a display.

## How the app fits together

CredExpress is a single process with a single window, written in Python with PyQt6 widgets. It has no server, no database and no network access. All the cryptography is done by `gpg`, which runs as a short-lived child process.

### Startup

`main()` in `__main__.py` does these steps in an order that matters:

1. Turn off core dumps, stay off the accessibility service, and install the exception hooks. The accessibility setting has to be in place before `QApplication` exists.
2. Read the command line. A file named there is saved in the config before anything else reads it, so the rest of the app never knows where the setting came from.
3. Create the `QApplication`.
4. Check the settings. If there is no usable credential file, the Settings dialog opens, and cancelling it ends the app.
5. Close the app's memory to other programs. This comes after Settings, because the desktop's folder chooser refuses requests from a process it can't inspect, and before the first password prompt.
6. Show the main window.

### The three screens

`MainWindow` holds the screens in a `QStackedWidget` and moves between them. The screens don't know about each other: they emit signals, and `MainWindow` acts on them.

| Screen | Signal | What `MainWindow` does |
|---|---|---|
| `UnlockPage` | `unlocked` (text, master password) | Parses the text and shows Search. |
| `UnlockPage` | `edits_unlocked` (master password) | Brings back the unsaved edits that were locked away. |
| `SearchPage` | `edit_requested` | Takes the edit lock, asks for confirmation, decrypts the file again, and shows Edit at the selected entry. |
| `EditPage` | `finished` (text, status note) | Releases the edit lock, parses the text again and shows Search. |

The file is read again when Edit opens, because it may have changed since it was unlocked.

### Locking

Locking happens after 5 minutes without input to the app. There is no Lock button, because closing the app does the same job. `MainWindow.lock()` closes any open menu or dialog, drops the master password and the entries, and returns to the Unlock screen.

Unsaved edits are the exception. `EditPage` keeps them, together with the master password, in a document that is taken out of the widget. The password typed next is compared with the kept one, and not tried on the file, which may have changed or disappeared in the meantime.

`IdleWatch` uses `CLOCK_BOOTTIME`, which keeps counting while the computer sleeps. It checks the time *before* it counts an event as activity. Otherwise the key press that wakes the computer would restart the clock.

### One editor at a time

`store.EditLock` takes an `flock` on the empty file `credexpress-edit.lock` in `$XDG_RUNTIME_DIR`. It covers every running copy of the app. The kernel drops the lock when the process ends, however it ends, so a crash can't leave it stuck.

### The User Guide window

**Options ▸ User Guide** opens `docs/USER_GUIDE.md` with windowchrome's markdown viewer. It holds nothing secret, so it stays open when the app locks, and closes with the main window. Every picture in that file needs a description between its brackets, because Qt silently leaves out one written as `![]`.

## The credential file

The user chooses the file. It can have any name that ends with `.gpg`, so never hard-code one.

```
# Section headers and any other lines are ignored by search
>Service Name, username, password
```

`entries.parse()` reads it by these rules:

- An entry has `>` as the very first character of its line.
- The first two commas separate the three parts, so a password may contain commas.
- Spaces and tabs around each part are dropped. Everything else is copied exactly as written: there is no quoting and no escaping.
- The username may be empty. An entry with no password is left out of the list.
- An entry with fewer than two commas can't be read. Search reports it by line number, never by its contents, since the line may contain a password.

`strip()` and `splitlines()` are deliberately not used on the fields and lines, because they also act on characters that can be part of a password, such as non-breaking spaces.

The text has to be valid UTF-8. Anything else is refused and not repaired. Line endings are the only thing ever changed: CRLF and a lone CR both become LF, because the editor can't hold a CR.

The editor must give back exactly the text it was given. `SecretEdit.text()` uses `toRawText()`, because `toPlainText()` turns non-breaking spaces into ordinary ones. After loading, the text is read back and compared, and the file isn't opened for editing if it differs.

Files stay compatible in both directions: plain `gpg -d` must always open what the app writes, and the app must open files made with plain `gpg -c`.

## Calling gpg

`gpg.py` offers `decrypt()`, `encrypt()` and `password_problem()`, and raises a different exception for each outcome: `WrongPassword`, `DamagedFile`, `NotEncrypted`, `BadPassword`, and `GpgError` for the rest. Their messages are fixed sentences that are safe to show.

- **Encryption** is symmetric AES-256. The key is derived from the master password with iterated and salted SHA-512, using the highest count `gpg` accepts (65,011,712), so that each guess is slow.
- **The count must always be given.** Without it, `gpg` starts `gpg-agent` just to ask for one.
- **`--no-symkey-cache`** stops `gpg` from handing the master password to `gpg-agent`, which outlives the app.
- **`--no-options`** ignores the user's `gpg.conf`, so that results are predictable.
- **All channels are sockets, never pipes,** including stdin and stdout. Any program of the same user can open another program's pipes through `/proc/<pid>/fd/`, and with pipes a small script could read the master password at every unlock. Linux doesn't let sockets be opened that way. So `subprocess.run(input=…)`, `capture_output` and `PIPE` must not be used here.
- **Success needs both exit code 0 and `DECRYPTION_OKAY`.** For an altered file, `gpg` writes the decrypted text first and fails afterwards. For a file that was packed but never encrypted, it exits with 0.

## Saving

`store.save()` checks everything before it replaces anything. The order of the steps matters:

1. Compare the file on disk with what was loaded. If something else changed it, stop and say so.
2. Encrypt the text in memory, decrypt it again, and compare the result with the original text.
3. Write the encrypted result to a temporary file in the same folder, with mode 0600, and flush it to disk.
4. Copy the current file to a `bak` folder beside it, as `<file name>-<unix time>`: for example `bak/creds.md.gpg-1798518191`. If that fails, nothing is saved.
5. Compare the file on disk again, because encrypting takes long enough for a sync program to have replaced it.
6. Put the temporary file in place of the old one in a single step.

A failure at any point leaves the credential file as it was, and the text still in the editor. If the credential file is a symbolic link, the link stays and its target is replaced. The `bak` folder is then beside the link.

Backups are encrypted, and are never overwritten or deleted. If the name is taken, a number is added. A new `bak` folder gets mode 0700, and permissions are never changed on anything the app didn't create.

## Settings

The config file is `~/.config/credexpress/credexpress-config.yaml`. It never holds a secret:

```yaml
# CredExpress configuration. Edit here or from Options > Settings.
creds_file: /home/you/Documents/credentials/creds.md.gpg
quoting_checked: true
```

- `creds_file` is the full path of the credential file.
- `quoting_checked` records that a one-time list has been shown, of entries that may contain stray quotes or backslashes. It starts over when the user switches to another file.

`config.problem()` is the only rule for whether settings can be used. The startup check, the command line and the Settings dialog's Save button all share it. The name has to end with `.gpg` and the folder has to exist, but the file itself may be missing, because the Unlock screen offers to create it. A missing folder is never created, since it is more likely a typo.

A path given on the command line goes through `config.use_file()`, which saves it for good. One that can't be used ends the app with a message, and the config stays as it was.

A change made in Settings applies at once if nothing is in use. While a file is unlocked, or unsaved edits are waiting behind the Unlock screen, it is only saved, and takes effect at the next start. So the config can name another file than the one in use, and nothing may write the running one back over it.

## Security design

This section explains the approach. `AGENTS.md` has the full rules, and a table of manual checks to repeat after a change to `gpg.py`, `clipboard.py`, `hardening.py`, `input_method.py`, the editor or the launcher. The test suite can't see what the desktop does, so those checks matter.

### The clipboard

A password is never put on the clipboard as ordinary text. GNOME saves its own copy of any text the moment it is copied, and offers it again as soon as the app clears the clipboard, quits or crashes. Clearing the clipboard therefore brings the password *back*.

Instead, `SecretText` keeps the text inside the app and answers each paste request itself:

- It answers nothing while a window of the app has focus, or in the first half second after copying. That is when GNOME asks for its copy, so what GNOME saves is empty. A real paste happens after the focus has moved to another app.
- It answers with the text until 20 seconds after copying, and with nothing from then on.
- Withdrawing only drops the app's own text and never touches the clipboard, so it can't wipe something copied elsewhere since.

Copies made in the editor can still be pasted back into the editor after the 20 seconds, so that text that was cut isn't lost. Dragging text out of the editor is switched off, because Qt deletes dragged text once it is dropped, even if the other app was given nothing.

### Memory

- `prctl(PR_SET_DUMPABLE, 0)` closes the app's memory to the user's other programs, and keeps its crashes from being saved.
- Settings lifts that while it is open, so that the desktop's folder chooser works, but only if no password has been typed since the app started. After that, Settings uses Qt's own folder chooser. Python and Qt don't erase the memory they free, so secrets can still be there after locking.
- `gpg` can't be protected in the same way. It depends on the Linux setting `kernel.yama.ptrace_scope` being 1 or higher, and so does the app until its own protection is on. The Unlock screen warns when the setting is lower or missing.
- `gpg`'s own crashes are covered by the installed package, which tells Ubuntu's crash reporter to ignore it.
- The installed launcher turns swap off for the app, where the system allows that.

### What other programs can ask for

- **The accessibility service** would let any of the user's programs read the open editor, so the app stays off it. The cost is that screen readers don't work.
- **The input method** is normally told what the focused field contains. The fields that can hold secrets answer that they are empty. Any new field of that kind needs the same `inputMethodQuery()` override, and every password field must be made with `password_field()`.

### Error reports

An exception's message can quote the data that caused it, and stderr can end up in the system journal on disk. So error reports give only the exception's type, file names and line numbers. Where an exception is replaced by a safe one, it is raised `from None`, because the original may hold the decrypted text. The copy that Python keeps of the last unhandled exception is dropped too.

### Known limits

The README and the User Guide state these for users, and should go on doing so:

- Root can read the app's memory, and anyone at the computer can use the app while it is unlocked.
- The desktop and its input method see every key typed.
- A program running as the user can imitate the app, or load code into it as it starts, for example with `LD_PRELOAD`. The launcher's `python3 -I` doesn't cover that, because the system's loader obeys the variable before Python starts.
- Python can't reliably erase memory, so traces can remain until the app is closed.
- Hibernation writes memory to disk.
- A crash reporter other than Ubuntu's may still save reports about `gpg`.
- Clipboard history tools, and some apps, keep what was pasted.
- Screen readers can't read the app.

It was built and tested on Ubuntu with GNOME on Wayland. The clipboard protection in particular hasn't been tried on other desktops.

## Tests and static checks

Both `./test.sh` and `./lint.sh` must stay clean, and a security fix gets a test that fails without it.

The tests use only the standard library's `unittest`. Importing the `tests` package points `HOME`, `GNUPGHOME` and `XDG_RUNTIME_DIR` at temporary folders before the app is imported, so your real config and keys are never touched. Qt runs with its `offscreen` platform, so no display is needed.

Some things to know when writing one:

- `helpers.py` has a fake credential file and base classes. `FastGpg` lowers the key derivation count, so that each `gpg` call takes milliseconds.
- A dialog that nobody answers would wait for ever, so the whole run prints where it is and gives up after 60 seconds.
- A test that opens the editor has to release its edit lock, or the next one meets a real "being edited in another window" box.
- `test_menus.py` checks that every link and picture in the User Guide leads somewhere.

`./lint.sh` runs `ruff` (see `ruff.toml`), `pyright` over the app package (see `pyrightconfig.json`) and `bash -n` over the shell scripts. `uv` fetches `ruff` and `pyright` on demand, so they aren't listed in `pyproject.toml`.

The code has to run on the versions pinned in `uv.lock` and also on the distribution's own Python and PyQt6, which the installed package uses.

## Packaging

### Building and installing

```bash
packaging/build-deb.sh
sudo apt install --reinstall ./dist/credexpress_0.1.0_all.deb
```

Or run `./build.sh`, which does both: it builds the package, then asks whether to install it (default no).

`--reinstall` matters when installing over an earlier build: a rebuild keeps the version from `pyproject.toml`, and apt skips a `.deb` whose version is already installed without looking at its contents.

Building needs only `dpkg-deb` and `/usr/bin/python3` with PyYAML, and the `windowchrome` checkout. `uv` isn't needed.

The package's Maintainer field comes from your `git config user.name` and `user.email`. Without git, or to override it, set it yourself:

```bash
CREDEXPRESS_MAINTAINER="Name <email>" packaging/build-deb.sh
```

When installing from inside your home folder, `apt` may end with a notice that the download was "performed unsandboxed as root". It's harmless, and the package still installs normally.

### What gets installed

| Path | What it is |
|---|---|
| `/usr/bin/credexpress` | The launcher. It also keeps the app's memory out of swap, where the system allows that. |
| `/usr/lib/credexpress/` | The `credexpress` package, a copy of `windowchrome`, and `docs/`, which **Options ▸ User Guide** opens. |
| `/usr/share/applications/credexpress.desktop` | The application-menu entry. |
| `/usr/share/icons/hicolor/*/apps/credexpress.png` | The menu and dock icon, at every size. |
| `/usr/share/doc/credexpress/copyright` | The license. |
| `/etc/apport/report-ignore/credexpress` | Tells Ubuntu's crash reporter not to save reports about `gpg`, which could contain passwords. This covers every use of `gpg` on the computer. |

The package works on Debian-based distributions that carry `python3-pyqt6` and Python 3.11 or newer. PyQt6 and PyYAML aren't bundled. The package depends on the distribution's own `python3-pyqt6`, `python3-yaml` and `gpg`, which `apt` installs along with it.

The launcher runs `python3 -I`, so that nothing in the user's Python environment or home folder can replace a module.

### Checks before packing

Before packing, the script checks that:

- every import between modules resolves to a file that was copied;
- the window icon and the User Guide are there, and every relative link in `docs/` leads to a file in the package;
- fake entries are read correctly;
- crash reports are turned off for `gpg`;
- the modules import (only the Qt-free ones if the build machine's `python3` has no PyQt6).

Because of the link check, **a markdown link in `docs/` must not point outside that folder.** Files such as `README.md` aren't in the package, so a link to one stops the build. Name them in plain text, as this guide does.

### Icons

The icons are checked in at every size. If `packaging/icons/source.png` changes, regenerate them:

```bash
uv run --no-project --with pillow packaging/icons/make-icons.py
```

`credexpress.desktop` and `setDesktopFileName("credexpress")` in `__main__.py` belong together. Renaming either one breaks the icon in the dock.

## The emergency viewer

`decrypt.sh` shows the whole credential file in a terminal, a page at a time, for when the app can't be run. Users keep a copy with their backups, so it must not depend on anything else in this project. It needs only `bash`, `gpg` and `less`, and isn't part of the package.

It never writes the decrypted text to a file, but it protects less than the app does. It uses pipes, because bash has nothing better, so while it runs, other programs of the same user could read what passes between it and `gpg`.

## Rules for changes

- **Add no dependency without agreement.** The set is PyQt6, PyYAML, windowchrome and the `gpg` program. A new one also needs a Debian package, and an entry in `Depends:` in `packaging/build-deb.sh`.
- **Keep the docs saying that real credentials are only for the installed package.**
- **Add no network access,** notifications, recent-file lists or saved searches.
- **Update the User Guide** when something changes for users, since the app shows it.
- **Connect code to documentation** with comments that name the markdown file in parentheses, such as `# See: (docs/DEVELOPER_GUIDE.md#saving)`.

These are not in this version: changing the master password, deleting old backups, generating passwords, importing or syncing, and locking when the desktop locks.
