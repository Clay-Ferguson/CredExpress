# CredExpress

A personal password manager for one user on Linux. All your usernames and passwords live in one encrypted file on your own computer, and one master password opens it.

CredExpress does two things with that file:

1. **Find and copy.** Type part of a service's name, press **Enter**, and paste the password where you need it. The password is never shown, and it can only be pasted for 20 seconds.
2. **Edit.** Open the whole file as plain text, right inside the app, change it, and save it encrypted again.

There is no account, no cloud and no browser extension. The file is an ordinary GPG file, so you can always open it without CredExpress.

![The Search screen: a list of services and usernames](docs/img/credexpress-search.png)

## Features

- **Quick search** that narrows the list as you type.
- **Copying without showing.** Search never displays a password, which helps when someone is looking or your screen is shared.
- **Copied passwords expire** after 20 seconds, or as soon as you close the app.
- **Simple editing.** Your entries are lines of plain text, with a Find bar to get around. You can add your own headings and notes, and they are encrypted too.
- **Automatic backups.** Every save keeps the previous version, encrypted, in a `bak` folder beside your file.
- **Careful saving.** The new version is checked before it replaces the old one. If anything goes wrong, your file stays as it was.
- **Automatic locking** after 5 minutes without input. Unsaved changes are kept, behind the master password.
- **Any file you like.** An existing file made with `gpg -c` works as it is, or CredExpress can create a new one.
- **A built-in User Guide,** under **Options ▸ User Guide**.

## Installing

CredExpress installs as a package on Ubuntu and other Debian-based distributions. If you have the `.deb` file, run this in the folder that holds it:

```bash
sudo apt install ./credexpress_0.1.0_all.deb
```

To build the package from this project instead, first put a copy of [windowchrome](https://github.com/Clay-Ferguson/windowchrome) in a folder beside this one. Then run the following, which builds the package and offers to install it:

```bash
./build.sh
```

Afterwards, "CredExpress" appears in your application launcher. The first time you open it, it asks which file holds your credentials, or where to create one.

To remove it, run `sudo apt remove credexpress`. Your credential file, its backups and your settings are untouched.

> **Use only the installed package with your real credentials.** Other programs you run can't change the installed files, but they could change the ones in this project folder, and so alter the program that takes your master password. The `./start.sh` script here is for development, with fake data.

## Your credential file

Each entry is one line:

```
# Section headers and any other lines are ignored by search
>Service Name, username, password
```

An entry starts with `>`, and commas separate its three parts. Only the first two commas count, so a password may contain commas. Write each password exactly as it is, without adding quotes or backslashes.

The file can have any name that ends with `.gpg`. To switch to another file, use **Options ▸ Settings**, or name the file when you start CredExpress from a terminal:

```bash
credexpress ~/Documents/work.gpg
```

CredExpress remembers that choice for the next time.

**The master password can't be recovered.** If you forget it, nothing can open the file. Keep a copy of the file somewhere else too, such as on a USB stick, because the automatic backups are on the same disk.

## Security

What CredExpress does to protect your passwords:

- **Strong encryption.** `gpg` encrypts the file with AES-256, set up so that guessing the master password is slow.
- **Nothing decrypted is saved.** Your passwords are decrypted only in memory, never into a file.
- **Other programs are kept out.** CredExpress stops the other programs you run from reading its memory. Part of that depends on a Linux setting that Ubuntu has on from the start. If your system doesn't, the Unlock screen warns you, and the User Guide explains how to change it.
- **Passwords don't stay on the clipboard,** even on desktops that keep their own copy of what you copied.
- **Edit asks before it shows anything,** because the editor displays every password.
- **It makes no network connections.**

What it can't protect against:

- Anyone with root access, or anyone sitting at your computer, can get at the passwords while the app is unlocked.
- The desktop sees every key you type, as it does in every app.
- A harmful program that already runs under your account could imitate CredExpress and ask for your master password, or slip its own code into CredExpress as it starts.
- Traces can stay in memory until the app is closed, even after it locks.
- Hibernation writes memory to disk, which matters if the disk isn't encrypted.
- On systems with a crash reporter other than Ubuntu's, a crash of `gpg` could leave a report that contains passwords.
- A clipboard history tool may keep what it sees, and some apps remember what was pasted into them.
- **Screen readers can't read CredExpress.** The service they rely on would show the whole file to any program that asked.

CredExpress was built and tested on Ubuntu with GNOME on Wayland. The clipboard protection in particular hasn't been tried on other desktops.

## Reading the file in an emergency

If CredExpress can't be run, the `decrypt.sh` script shows the whole file in a terminal, a page at a time. It asks for the path of the file and the master password, and never writes the decrypted text to a file.

```bash
./decrypt.sh
```

Space shows the next page, `/word` searches, and `q` quits and takes the text off the screen.

It isn't part of the installed package. **Keep a copy with a backup of your credential file,** on a USB stick for example, and use that one with your real master password, not the one in this folder. It protects less than the app does: while it runs, other programs you run could read what passes between it and `gpg`.

## Learning more

The [User Guide](docs/USER_GUIDE.md) walks through everything, from the first launch to restoring a backup. The app shows the same guide under **Options ▸ User Guide**.

## Architecture

CredExpress is a native Linux desktop application written in **Python**, with a user interface built from **PyQt6** (Qt 6) widgets. It isn't a web or Electron app, and it has no server and no database.

| Part | Technology |
|---|---|
| Language | Python 3.11 or newer |
| User interface | PyQt6 widgets, with [windowchrome](https://github.com/Clay-Ferguson/windowchrome), a small shared library for window frames and styling |
| Encryption | The system's `gpg` program |
| Credentials | One GPG-encrypted UTF-8 text file |
| Settings | One YAML file, read with PyYAML |
| Development tools | `uv` for the environment, `unittest` for tests, `ruff` and `pyright` for static checks |
| Packaging | A Debian package that uses the distribution's own Python and PyQt6 |

It runs as one process with one window, which has three screens: Unlock, Search and Edit. The code that handles encryption, the file format, saving and settings doesn't depend on Qt, so it is separate from the screens and can be tested without a display. `gpg` runs as a short-lived child process each time something is encrypted or decrypted, and is the only other program that is given the decrypted text, apart from the password you paste into an app.

The [Developer Guide](docs/DEVELOPER_GUIDE.md) covers the rest: setting up, the code layout, the security design, testing and packaging.
