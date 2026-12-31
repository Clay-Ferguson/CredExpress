"""The User Guide window, and where its text lives.

The guide is a markdown file under `docs/`, shown by `windowchrome.show_markdown()`, as
in Crenel. The same file is the repository's documentation and the app's.

It holds nothing secret, so it is an ordinary window that can stay open beside the app,
and locking leaves it alone.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QWidget
from windowchrome import show_markdown

from . import APP_NAME

# `docs/` sits beside the package. `packaging/build-deb.sh` installs it into
# /usr/lib/credexpress, also beside the package, for this reason.
DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"


def show_user_guide(parent: QWidget | None = None) -> None:
    """Open the guide, or bring it to the front if it is open already."""
    show_markdown(
        DOCS_DIR / "USER_GUIDE.md",
        parent,
        title=f"User Guide — {APP_NAME}",
        shared_look=True,
    )
