"""The config file: which folder holds the credential file. No Qt, and no secrets.

One YAML file at `CONFIG_PATH`. `load_settings()` and `save_settings()` are the
whole of what the rest of the app needs, and `problem()` is the one rule for "good
enough to start with", shared by the startup check and the dialog's Save button.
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

HEADER = "# CredExpress configuration. Edit here or from Options > Settings.\n"


class Settings(NamedTuple):
    """The data folder as an absolute path ("" means not set), and whether the user
    has been shown the one-time list of entries that may contain stray quoting."""

    data_dir: str = ""
    quoting_checked: bool = False

    def with_data_dir(self, data_dir: str) -> Settings:
        """These settings for `data_dir`. Another folder means another file, which
        the one-time check hasn't seen."""
        return Settings(data_dir, self.quoting_checked and data_dir == self.data_dir)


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
    data_dir = loaded.get("data_dir")
    return (
        Settings(
            data_dir=normalize(data_dir) if isinstance(data_dir, str) else "",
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

    The folder must exist already: the folder picker can create one, so there is no
    need to guess at creating one from a typo.
    """
    if not settings.data_dir:
        return "Choose the folder that holds your credential file."
    if not os.path.isdir(settings.data_dir):
        return "The data folder does not exist."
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
