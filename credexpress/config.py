"""The config file: which credential file to use. No Qt, and no secrets.

One YAML file at `CONFIG_PATH`. `load_settings()` and `save_settings()` are the
whole of what the rest of the app needs, and `problem()` is the one rule for "good
enough to start with", shared by the startup check, the command line and the
dialog's Save button.
"""

from __future__ import annotations

import os
import tempfile
from typing import NamedTuple

import yaml

CONFIG_PATH = os.path.expanduser("~/.config/credexpress/credexpress-config.yaml")

# Files the program reads at run time, kept inside the package so they travel with
# it: the same place in a checkout and under /usr/lib/credexpress.
DATA_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "data")
# The app's logo: the window's own icon, and the picture on the Unlock screen.
ICON = os.path.join(DATA_DIR, "credexpress.png")

# What the name of a credential file has to end with.
EXTENSION = ".gpg"

HEADER = "# CredExpress configuration. Edit here or from Options > Settings.\n"


class Settings(NamedTuple):
    """The credential file as an absolute path ("" means not set), and whether the user
    has been shown the one-time list of its entries that may contain stray quoting."""

    creds_file: str = ""
    quoting_checked: bool = False

    def with_creds_file(self, creds_file: str) -> Settings:
        """These settings for `creds_file`. The one-time check hasn't seen another
        file. Only the current one is remembered, so going back to it checks it again."""
        return Settings(creds_file, self.quoting_checked and creds_file == self.creds_file)


def normalize(path: str) -> str:
    """`path` with `~` expanded and made absolute; "" stays "" (not set)."""
    path = path.strip()
    if not path:
        return ""
    return os.path.abspath(os.path.expanduser(path))


def load_settings() -> tuple[Settings, str | None]:
    """The saved settings, plus a message if the file could not be read.

    A missing file is not an error, only a first run. An unreadable or malformed one
    is, because the Settings dialog opened over it will *replace* the file on Save,
    and whoever broke it by hand needs to know that first. Every failure still
    yields usable, empty settings.
    """
    try:
        with open(CONFIG_PATH, encoding="utf-8") as handle:
            loaded = yaml.safe_load(handle)
    except FileNotFoundError:
        return Settings(), None
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        return Settings(), str(exc)
    # safe_load returns None for an empty file, and could return a scalar or a list
    # for a file that parses but isn't a mapping.
    if loaded is None:
        return Settings(), None
    if not isinstance(loaded, dict):
        return Settings(), "The config file does not contain a YAML mapping."
    creds_file = loaded.get("creds_file")
    return (
        Settings(
            creds_file=normalize(creds_file) if isinstance(creds_file, str) else "",
            quoting_checked=loaded.get("quoting_checked") is True,
        ),
        None,
    )


def save_settings(settings: Settings) -> None:
    """Write `settings` to `CONFIG_PATH`, replacing whatever was there.

    Atomic: the new contents go to a temporary file beside the config, which then
    replaces it, so a failed write leaves the old file whole. A config that is a
    symlink (into a dotfiles repo, say) is followed, so the link survives.

    Raises OSError if the folder can't be created or the file written.
    """
    target = os.path.realpath(CONFIG_PATH)
    directory = os.path.dirname(target)
    os.makedirs(directory, exist_ok=True)
    # safe_dump rather than an f-string, so a path containing a colon, a quote or a
    # leading `~` is quoted the way YAML needs it to be.
    body = yaml.safe_dump(settings._asdict(), sort_keys=False, allow_unicode=True)
    fd, temp = tempfile.mkstemp(dir=directory, prefix=".credexpress-config-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(HEADER + body)
        os.replace(temp, target)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def problem(settings: Settings) -> str | None:
    """What stops `settings` from being used, or None if nothing does.

    The file itself may be missing, because the Unlock screen offers to create it. Its
    folder may not: that is more likely a typo than a wish for a new folder.
    """
    path = settings.creds_file
    if not path:
        return (
            "Choose your credential file, or type the full path of a new one. Its name "
            f"must end with {EXTENSION}."
        )
    # splitext, so that a file named just ".gpg" is refused too.
    if os.path.splitext(path)[1] != EXTENSION:
        return f"The file name must end with {EXTENSION}."
    if os.path.isdir(path):
        return "That is a folder, not a file."
    if not os.path.isdir(os.path.dirname(path)):
        return "The folder for that file does not exist."
    return None


def use_file(path: str) -> str | None:
    """Make `path`, from the command line, the credential file from now on.

    What went wrong, with the config left as it was, or None if nothing did. A config
    that can't be read is replaced, since the file is the one thing it is there to say.
    """
    # Not normalize(): the shell has expanded any `~` already, and spaces around a
    # name that comes from the shell are part of it.
    settings = load_settings()[0].with_creds_file(os.path.abspath(path) if path else "")
    issue = problem(settings)
    if issue:
        return issue
    try:
        save_settings(settings)
    except OSError as exc:
        return f"{CONFIG_PATH} could not be saved: {exc.strerror}."
    return None


def nearest_existing_dir(path: str) -> str:
    """The closest existing directory at or above `path`, else the home folder."""
    path = normalize(path)
    while path:
        if os.path.isdir(path):
            return path
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return os.path.expanduser("~")
