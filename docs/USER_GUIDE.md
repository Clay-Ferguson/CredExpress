# CredExpress User Guide

## Contents

- [What CredExpress Is](#what-credexpress-is)
- [Installing](#installing)
- [First Launch](#first-launch)
  - [If you already have a file](#if-you-already-have-a-file)
  - [If you're starting fresh](#if-youre-starting-fresh)
- [Unlocking](#unlocking)
  - [Using a different file](#using-a-different-file)
  - [If you see a warning about other programs](#if-you-see-a-warning-about-other-programs)
- [The Menus](#the-menus)
- [Finding and Copying a Password](#finding-and-copying-a-password)
- [Editing Your Entries](#editing-your-entries)
  - [Finding text](#finding-text)
  - [Copying from the editor](#copying-from-the-editor)
  - [Saving](#saving)
- [Locking](#locking)
- [Backups](#backups)
- [Opening the File Without CredExpress](#opening-the-file-without-credexpress)
- [What CredExpress Can't Do](#what-credexpress-cant-do)
- [When Something Goes Wrong](#when-something-goes-wrong)

## What CredExpress Is

CredExpress keeps all your usernames and passwords in one encrypted text file. You unlock it with a master password, type part of a service's name, press **Enter**, and paste the password where you need it. The password itself is never shown on the way.

When something needs adding or changing, you edit the file as plain text, right inside the app.

![The Search screen: a list of services and usernames](img/credexpress-search.png)

The file is an ordinary GPG file. If CredExpress ever stops working, you can still open it with `gpg` (see [Opening the File Without CredExpress](#opening-the-file-without-credexpress)).

## Installing

If you have a `credexpress_…_all.deb` file, install it with:

```bash
sudo apt install ./credexpress_0.1.0_all.deb
```

`apt` fetches everything CredExpress needs along with it. To build the package yourself, run `./build.sh` in the CredExpress folder. The file lands in `dist/`, and the script offers to install it for you. If you're installing over a copy with the same version number, add `--reinstall` after `install`.

Afterwards, "CredExpress" appears in your application launcher.

**Always use this installed copy for your real passwords.** The project folder also has a `start.sh` that runs the app directly, but that's only for working on CredExpress itself, with made-up data. Other programs could change the files in that folder. They can't change the installed ones.

To remove it, run `sudo apt remove credexpress`. Your credential file, its backups and your settings are untouched.

## First Launch

The first time you open CredExpress, it shows its **Settings** window, because it needs to know which file holds your credentials. Give it the full path of the file, then click **Save**. The file can have any name that ends with `.gpg`. If something is wrong with the path, a message under it says what, and **Save** stays greyed out.

If you click **Cancel** instead, CredExpress simply closes.

### If you already have a file

Its name has to end with `.gpg`, and it has to be encrypted with a password, as `gpg -c` does. Click **Browse…** to pick it, and CredExpress uses it as it is.

The first time you unlock it, you may see a list titled **Check these entries**. Passwords are copied exactly as they're written, so if you once added quotes or backslashes that aren't part of the real password, they'd be copied too. The list names the entries worth checking. It's shown only once, unless you switch to another file.

### If you're starting fresh

Type the full path of the file you want, such as `~/Documents/creds.md.gpg`. The folder has to exist already. After you click **Save**, CredExpress says there's no such file yet and shows a **Create it…** button. You choose a master password and type it twice.

**The master password can't be recovered.** If you forget it, nothing can open the file, so choose one you'll remember.

The new file holds only a short explanation of the format. Unlock it, then click **Edit** to add your first entries.

## Unlocking

Type your master password and press **Enter**, or click **Unlock**. CredExpress remembers the master password until it locks or closes, because saving your changes needs it.

### Using a different file

Choose **Options ▸ Settings** from the menu bar, and enter the path of the other file. On the Unlock screen, the change applies right away. If your passwords are open, or unsaved changes are waiting, CredExpress keeps using the current file and switches the next time you start it. Changing the setting doesn't move or rename any file.

You can also name the file when you start CredExpress from a terminal:

```bash
credexpress ~/Documents/work.gpg
```

This changes the setting for good, so CredExpress keeps opening that file from then on, even when you start it from its icon. It only remembers one file. To go back to the other one, name it the same way or choose it in **Settings**.

If the path can't be used, for example because the name doesn't end with `.gpg`, the terminal shows why, CredExpress doesn't start, and the setting stays as it was. A CredExpress window that's already open isn't affected.

### If you see a warning about other programs

The Unlock screen may say that your computer's settings let any program you run read the master password. Linux can stop programs from reading each other's memory. Ubuntu does that from the start, but some other systems don't. CredExpress still works, but a harmful program could take your master password when you unlock.

To see the setting, open a terminal and run:

```bash
cat /proc/sys/kernel/yama/ptrace_scope
```

If it says `0`, you can turn the protection on with these two commands. The first one saves the setting, and the second one applies it:

```bash
echo 'kernel.yama.ptrace_scope = 1' | sudo tee /etc/sysctl.d/99-ptrace.conf
sudo sysctl -p /etc/sysctl.d/99-ptrace.conf
```

Then close CredExpress and open it again, and the warning is gone. If it comes back after you restart the computer, another file in `/etc/sysctl.d` is setting it to `0`.

The main side effect is that debugging tools, such as `gdb` and `strace`, need `sudo` to attach to a program that's already running.

If it says "No such file or directory", your system's Linux kernel doesn't have this protection turned on, and these commands can't add it.

## The Menus

| Menu item | What it does |
|---|---|
| **File ▸ Exit** | Closes CredExpress, just like the window's close button |
| **Options ▸ Settings** | Changes which credential file CredExpress uses |
| **Options ▸ User Guide** | Opens this guide in a window of its own, which can stay open while you work |

## Finding and Copying a Password

Start typing any part of the service's name. The list narrows as you type, and capitals don't matter. Clear the field to see everything again.

| To do this | Do this |
|---|---|
| Move through the list | **Up**, **Down**, **Page Up** and **Page Down**, even while you're typing |
| Copy the selected password | **Enter**, a double-click, or **Copy password** |
| Copy the selected username | **Copy username** |

Then click into the other app and paste. The line at the bottom tells you what was copied and how long you have:

- **You have 20 seconds.** After that, pasting gives nothing. Copy it again if you need more time.
- **Closing CredExpress ends it at once,** so paste before you close.
- **Copying something else** in another app is fine. CredExpress never wipes what other apps have copied.

A username shown as "none" means the entry doesn't have one.

If you see a message such as "Line 4 couldn't be read", that line starts with `>` but doesn't have all three parts. The rest of the file still works. Click **Edit** and go to that line to fix it. The editor shows the current line number at the bottom left.

## Editing Your Entries

Click **Edit**. The editor **shows every password in the file**, so CredExpress first asks **Display and Edit All Passwords now?** Click **Yes** to go ahead. If you clicked **Edit** by mistake, or you're sharing your screen, click **No** or press **Enter**, and nothing is shown.

The editor opens at the entry that's selected in the list. Its service name is already in the **Find** bar, so to change an entry, click it in the list first and then click **Edit**. To search for something else, just start typing.

![The Edit screen: the whole file as text, with the Find bar above it](img/credexpress-edit.png)

The line your cursor is on is lightly tinted across its full width, so you can see at a glance which entry you're in.

Each entry is one line:

```
>Service Name, username, password
```

- The line starts with `>`, with nothing before it.
- Commas separate the three parts. Only the first two count, so a password can contain commas. A service name or username can't.
- Write the password exactly as it is. Don't add quotes, and don't put a backslash before special characters.
- If there's no username, leave it empty: `>Home Wi-Fi, , the-password`
- Every line that doesn't start with `>` is ignored by search. Use such lines for headings, notes and blank space.

Everything in the file is encrypted, so the notes are as safe as the passwords.

### Finding text

Type in the **Find** bar at the top. Every match is highlighted, and a count such as "2 of 3" shows where you are.

| Key | What it does |
|---|---|
| **Ctrl+F** | Goes to the Find bar, taking any text you've selected along |
| **Enter** or **F3** | Next match |
| **Shift+Enter** or **Shift+F3** | Previous match |
| **Esc** | Back to the text |

**Enter** and **Esc** do this in the Find bar. In the text itself, **Enter** always starts a new line.

### Copying from the editor

Cut, copy and paste work as usual inside the editor. Anything you copy to *another* app follows the same 20-second rule. Dragging text out with the mouse is switched off, because the text could be lost on the way.

### Saving

Click **Save**. The file is encrypted and saved, the editor closes, and you're back at the list. **Save** is greyed out until you've changed something.

**Cancel** closes the editor. If you have unsaved changes, it asks first whether to save or discard them. Closing the window or choosing **File ▸ Exit** does the same.

## Locking

Close CredExpress when you're done with it, or when you step away. While it's unlocked, anyone at your computer can copy your passwords, or see them all with **Edit**. The next time you open it, it asks for your master password again.

In case you forget, CredExpress locks by itself after 5 minutes without any typing or mouse movement in its windows. Time your computer spends asleep counts too. To carry on, enter your master password.

If it locks while you have unsaved changes, they aren't lost. The screen says **Locked with unsaved changes**, and your master password brings them back. If you try to close CredExpress in that state, it warns you, because closing would lose them.

## Backups

Each time you save, the previous version is kept in a folder named `bak`, beside your credential file. The backups are encrypted just like the file itself, and each one opens with the master password that was in use when it was made. CredExpress never deletes them, so remove old ones yourself if they pile up.

The number at the end of a backup's name is the time it was made. To read it as a date:

```bash
date -d @1798518191
```

To go back to a backup, close CredExpress and open a terminal in the folder that holds your credential file. The commands below are for a file named `creds.md.gpg`, so use your own file's name instead. First set the current file aside:

```bash
mv creds.md.gpg creds.md.gpg.old
```

Then copy the backup into its place, using the name of the one you want:

```bash
cp -p bak/creds.md.gpg-1798518191 creds.md.gpg
```

The `bak` folder is on the same disk as your file, so it doesn't help if the disk fails. **Keep a copy of your credential file somewhere else too.** It's encrypted, so a USB stick is fine.

## Opening the File Without CredExpress

In a terminal, in the folder that holds your credential file, and with its name in place of `creds.md.gpg`:

```bash
gpg --no-symkey-cache -d creds.md.gpg
```

This asks for your master password and prints the whole file, every password included, so close the terminal afterwards. `--no-symkey-cache` stops `gpg` from remembering the master password.

Avoid saving the decrypted text to a file. If CredExpress finds an unencrypted copy beside your file, with the same name but without `.gpg`, it warns you, but it doesn't read or delete it.

## What CredExpress Can't Do

It takes care to keep your passwords in its own memory and nowhere else, but some things are out of its reach:

- **Someone with administrator (root) access** to your computer can get at the passwords while CredExpress is unlocked.
- **A harmful program running under your account** could imitate CredExpress and ask for your master password, or slip its own code into CredExpress as it starts.
- **Hibernating** writes memory to disk, including anything that was unlocked. Close CredExpress first, or use an encrypted disk. The automatic lock isn't enough, because traces can stay in memory after it.
- **Clipboard history tools** may keep a password you copied, and some apps remember what was pasted into them.
- **Screen readers can't read CredExpress.** The service they rely on would let any program read the open editor, so CredExpress stays off it.

This version also can't change the master password, generate passwords, import from other password managers, or sync between computers. It doesn't lock when your desktop locks, only after its own 5 minutes.

## When Something Goes Wrong

- **"Wrong master password."** Type it again, and check Caps Lock.
- **"The file is damaged, or has been altered since it was saved."** Nothing from such a file is shown or used. Go back to a [backup](#backups). You also see this if the file was encrypted for a GPG key instead of with a password, which CredExpress can't open.
- **"The file isn't a password-encrypted GPG file."** The file's name ends with `.gpg`, but it holds something else, such as ordinary text.
- **"… was changed by something else after it was opened."** Another program, such as a sync tool, replaced the file while you were editing. Nothing was saved, so the other version is safe, and your text is still in the editor. Note which entries you changed, click **Cancel** and discard, then click **Edit** again and make the changes in the new version.
- **"The credentials are being edited in another window."** Only one editor can be open at a time. Close the other CredExpress window's editor first.
- **"The file contains characters that the editor would change"** The file holds something the editor can't show faithfully, so it isn't opened for editing. Searching and copying still work.
- **"The credential file has been replaced by one with a different master password."** This can appear when you click **Edit**, if another program replaced the file after you unlocked it. Close CredExpress and open it again, then enter the password that belongs to the new file.
- **"Not saved"** The message says why. Your credential file wasn't replaced, and your text is still in the editor.
- **"CredExpress — internal error"** This is a bug in CredExpress itself. The details never include your data, so they're safe to pass on. If you were editing, your text is still there to save.
