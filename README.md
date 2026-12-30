# CredExpress

A personal password manager for one user on Linux. All your credentials live in one GPG-encrypted text file, which can have any name ending in `.gpg`. CredExpress does two things with it:

1. **Find and copy.** Search by service name, then copy the username or password. The password is never shown, and it can only be pasted for 20 seconds.
2. **Edit.** Open the whole file as plain text, at the entry selected in the list, change it, and save it encrypted again.

Decrypted text exists only in the app's memory. It is never written to disk, not even to a temporary file, and the only program it is handed to is `gpg`. The file stays an ordinary GPG file, so `gpg -d` can always open it without CredExpress.

![](docs/img/credexpress-search.png)

> **Use only the installed package with your real credentials.** Its files belong to root, so other programs you run can't change them. This project folder is different: anything running as you, or in a virtual machine that shares the folder, could alter the program that takes your master password. `./start.sh` is for development, with fake data.

## Installing

```bash
packaging/build-deb.sh
sudo apt install --reinstall ./dist/credexpress_0.1.0_all.deb
```

`--reinstall` matters when installing over an earlier build: a rebuild keeps the version from `pyproject.toml`, and apt skips a `.deb` whose version is already installed without looking at its contents.

Or run `./build.sh`, which does both: it builds the package, then asks whether to install it (default no).

The package works on Debian-based distributions that carry `python3-pyqt6` and Python 3.11 or newer. It installs:

| Path | What it is |
|---|---|
| `/usr/bin/credexpress` | The launcher. It also keeps the app's memory out of swap, where the system allows that. |
| `/usr/lib/credexpress/` | The `credexpress` package, a copy of `windowchrome`, and `docs/`, which **Options ▸ User Guide** opens. |
| `/usr/share/applications/credexpress.desktop` | The application-menu entry. |
| `/usr/share/icons/hicolor/*/apps/credexpress.png` | The menu and dock icon, at every size. |
| `/etc/apport/report-ignore/credexpress` | Tells Ubuntu's crash reporter not to save reports about `gpg`, which could contain your passwords. This covers every use of `gpg` on the computer. |

PyQt6 and PyYAML aren't bundled. The package depends on the distribution's own `python3-pyqt6`, `python3-yaml` and `gpg`, which `apt` installs along with it. `uv` isn't needed.

Building needs only `dpkg-deb`, which every Debian system has, and the `windowchrome` checkout described below. Before packing, the script checks that every import between modules resolves to a file that was copied, that the window icon and the User Guide are there, that fake entries are read correctly, that crash reports are turned off for `gpg`, and that the modules import (only the Qt-free ones if the build machine's `python3` has no PyQt6).

The package's Maintainer field comes from your `git config user.name` and `user.email`. Without git, or to override it, set it yourself:

```bash
CREDEXPRESS_MAINTAINER="Name <email>" packaging/build-deb.sh
```

When installing from inside your home folder, `apt` may end with a notice that the download was "performed unsandboxed as root". It's harmless, and the package still installs normally.

Remove the package with `sudo apt remove credexpress`. Your credential file, its backups and `~/.config/credexpress` are untouched.

## The credential file

```
# Section headers and any other lines are ignored by search
>Service Name, username, password
```

- An entry has `>` as the very first character of its line.
- The first two commas separate the three parts, so a password may contain commas.
- Spaces and tabs around each part are dropped. Everything else is copied exactly as written: there is no quoting and no escaping.
- The username may be empty. An entry with no password is left out of the list.
- An entry with fewer than two commas can't be read. Search reports it by line number, never by its contents.

A file made with plain `gpg -c` works as it is, as long as its name ends with `.gpg`. If you give CredExpress the path of a file that doesn't exist yet, it offers to create it.

## Reading the file in an emergency

If CredExpress can't be run, `decrypt.sh` shows the whole file in a terminal, a page at a time. It needs only `bash`, `gpg` and `less`. It asks for the path of the file and the master password, and never writes the decrypted text to a file.

```bash
./decrypt.sh
```

Space shows the next page, `/word` searches, and `q` quits and takes the text off the screen.

It isn't part of the installed package. **Keep a copy with a backup of your credential file,** on a USB stick for example, and use that one with your real master password, not the one in this folder, for the reason given at the top. It protects less than the app does: while it runs, other programs running as you could read what passes between it and `gpg`.

## Saving

Saving checks everything before it replaces anything:

1. If the file on disk changed since it was opened, saving stops and says so.
2. The text is encrypted in memory, decrypted again, and compared with the original text.
3. The current file is copied to a `bak` folder beside it, as `<file name>-<unix time>`: for example `bak/creds.md.gpg-1798518191`. If that fails, nothing is saved.
4. The new file replaces the old one in a single step.

A failure at any point leaves the credential file as it was, and your text still in the editor. Backups are encrypted too, and are never deleted by CredExpress.

## Settings

There is one setting, the full path of your credential file. Its name has to end with `.gpg`. CredExpress asks for it on first run, and again if the folder it is in disappears. To change it, use **Options ▸ Settings**. On the Unlock screen the change applies at once. While your credentials are unlocked, or unsaved changes are waiting, it takes effect the next time CredExpress starts. The setting is stored in `~/.config/credexpress/credexpress-config.yaml`, which never holds a secret:

```yaml
# CredExpress configuration. Edit here or from Options > Settings.
creds_file: /home/you/Documents/credentials/creds.md.gpg
quoting_checked: true
```

`quoting_checked` records that a one-time list has been shown, of entries that may contain stray quotes or backslashes. It starts over when you switch to another file.

### Switching files from the command line

```bash
credexpress ~/Documents/work.gpg
```

This saves the file as the setting before the app starts, so it is also the one used every time after that. To go back, name the other file the same way, or use **Options ▸ Settings**. Only the current file is remembered. If the name doesn't end with `.gpg`, or its folder doesn't exist, CredExpress says so in the terminal and stops, and the setting stays as it was. A copy that is already running keeps using its own file.

## Security

What CredExpress does to keep secrets in its own memory:

- **Encryption** is done entirely by `gpg`: AES-256, with the highest work factor `gpg` accepts, so that guessing the master password is slow.
- **The clipboard** never gets the password as ordinary text. CredExpress answers each paste itself, and stops after 20 seconds or when it closes. Simply clearing the clipboard doesn't work on GNOME, which keeps its own copy of anything copied and brings it back.
- **Other programs you run** can't read its memory, the data it exchanges with `gpg`, or the open editor through the desktop's accessibility service. For `gpg`, and for the app while it starts, that depends on the Linux setting `kernel.yama.ptrace_scope` being 1 or higher, as it is on Ubuntu. Where it isn't, the Unlock screen shows a warning, and the User Guide explains how to change it.
- **Crashes** don't write its memory to disk, and error messages never quote your data. On Ubuntu, the installed package also stops crash reports about `gpg`, which holds your passwords while it works. A system with a different crash reporter may still save those.
- **After 5 minutes** without input it locks. Unsaved edits are kept, behind the master password.
- **The master password** is kept in memory from unlocking until the app locks or closes, because saving needs it.
- **Edit asks before it shows anything,** since the editor displays every password and your screen may be shared.
- **It makes no network connections**, and shows no notifications.

What it can't protect against:

- Anyone with root access can still get at the passwords while the app is unlocked, and so can anyone sitting at your computer.
- The desktop and its input method see every key you type, as they do in every app.
- A program that already runs as you could imitate CredExpress and ask for your master password, or get its own code loaded into CredExpress as it starts, for example with the `LD_PRELOAD` variable.
- Python can't reliably erase memory, so traces can remain until the app is closed.
- Hibernation writes memory to disk, which matters if the disk isn't encrypted.
- A clipboard history tool may keep what it sees, and some apps remember what was pasted into them.
- **Screen readers can't read CredExpress.** The accessibility service they use would show the whole file to any program that asked.

It was built and tested on Ubuntu with GNOME on Wayland. The clipboard protection in particular hasn't been tried on other desktops.

## Development

```bash
./start.sh     # run from the checkout, with fake data only
./test.sh      # the tests, or ./test.sh tests.test_store for one module
./lint.sh      # ruff, pyright and a syntax check of the shell scripts
```

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/), which creates and refreshes the virtualenv from `pyproject.toml` on every run. There is no install step. `ruff` and `pyright` are fetched by `uv` on demand, and the tests use only the standard library. Both `./test.sh` and `./lint.sh` must stay clean.

`./start.sh` reads the same `~/.config/credexpress` as the installed app. To keep them apart, give it a home folder of its own:

```bash
mkdir -p /tmp/cred-dev && UV_CACHE_DIR="$HOME/.cache/uv" HOME=/tmp/cred-dev ./start.sh
```

### The `windowchrome` sibling project

The title bar, window border, wide scroll bar, menu styling and User Guide viewer come from **[windowchrome](https://github.com/Clay-Ferguson/windowchrome)**, a small PyQt6 library shared by several apps. It is not on PyPI. `pyproject.toml` finds it by path, in a folder that must sit beside this one:

```
projects/
├── CredExpress/
└── windowchrome/          <- must be a sibling, and named this
```

If it is missing, `./start.sh` fails immediately with an unresolved path dependency.

## Layout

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
| `tests/` | The tests. Fake data only, in temporary folders. |
| `decrypt.sh` | Shows the credential file in a terminal, for emergencies. Not in the package. |
| `build.sh` | Runs `build-deb.sh`, then offers to `sudo apt install` the result. |
| `packaging/` | `build-deb.sh`, the desktop entry template, and `icons/` with `source.png` and `make-icons.py`, which regenerates the icons: `uv run --no-project --with pillow packaging/icons/make-icons.py`. |
| `docs/` | The User Guide and its screenshots. Shipped in the package, because the app shows them. |

See [USER_GUIDE.md](/docs/USER_GUIDE.md) for a walkthrough aimed at using the app rather than working on it. The app shows the same file under **Options ▸ User Guide**.
