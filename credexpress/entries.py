"""Reading the decrypted text into entries. No Qt, and nothing is changed.

The format is one entry per line:

    # Section headers and any other lines are ignored by search
    >Service Name, username, password

There is no quoting and no escaping, on purpose: the user edits this file by hand
as plain text, and what is copied must be exactly what is written there.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

MARKER = ">"

# What gets trimmed from the ends of a field. Not a bare strip(), which also
# removes non-breaking spaces and other characters that could be part of a password.
TRIM = " \t"


@dataclass(frozen=True, slots=True)
class Entry:
    """One line of the file. Printing or logging it doesn't show the password."""

    service: str
    username: str
    password: str = field(repr=False)
    line: int

    @property
    def name(self) -> str:
        """What to call this entry on screen."""
        return self.service or f"(no name, line {self.line})"


@dataclass(frozen=True, slots=True)
class Parsed:
    """The entries, in file order, and the numbers of the lines that weren't readable."""

    entries: tuple[Entry, ...]
    malformed: tuple[int, ...]


def parse(text: str) -> Parsed:
    """Every entry in `text`. Line numbers start at 1, as in an editor.

    An entry line has ">" as its very first character. Only the first two commas
    separate fields, so a password may contain commas. An entry with no password
    is skipped, since there is nothing to copy.
    """
    entries: list[Entry] = []
    malformed: list[int] = []
    # Not splitlines(), which also breaks lines at form feeds and other characters
    # that could be part of a password.
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for number, line in enumerate(lines, start=1):
        if not line.startswith(MARKER):
            continue
        fields = line[len(MARKER) :].split(",", 2)
        if len(fields) < 3:
            malformed.append(number)
            continue
        service, username, password = (value.strip(TRIM) for value in fields)
        if password:
            entries.append(Entry(service, username, password, number))
    return Parsed(tuple(entries), tuple(malformed))


def matching(entries: Iterable[Entry], query: str) -> list[Entry]:
    """The entries whose service name contains `query`, ignoring case, in file order."""
    wanted = query.strip().casefold()
    return [entry for entry in entries if wanted in entry.service.casefold()]


def maybe_escaped(entries: Iterable[Entry]) -> list[Entry]:
    """Entries that may have been written with quoting that isn't part of the value.

    Backslashes, quotes and repeated spaces are all copied exactly as written, so
    an entry written the way a shell would want it copies wrongly.
    """

    def odd(value: str) -> bool:
        return any(mark in value for mark in ("\\", "'", '"', "  "))

    return [entry for entry in entries if odd(entry.username) or odd(entry.password)]
