"""The User Guide window, and where its text lives.

The guide is a markdown file under `docs/`, shown by `windowchrome.show_markdown()`, as
in Crenel. The same file is the repository's documentation and the app's.

It holds nothing secret, so it is an ordinary window that can stay open beside the app,
and locking leaves it alone.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QWidget
from windowchrome import MarkdownDialog, apply_frame, apply_scrollbars, show_markdown

from . import APP_NAME
from .style import SCROLLBAR_HANDLE, button

# `docs/` sits beside the package. `packaging/build-deb.sh` installs it into
# /usr/lib/credexpress, also beside the package, for this reason.
DOCS_DIR = Path(__file__).resolve().parent.parent / "docs"

# Smaller than the buttons and fields, because this is a page of reading.
TEXT_POINT_SIZE = 13


def show_user_guide(parent: QWidget | None = None) -> MarkdownDialog:
    """Open the guide, or bring it to the front if it is open already."""
    dialog = show_markdown(
        DOCS_DIR / "USER_GUIDE.md",
        parent,
        title=f"User Guide — {APP_NAME}",
        button_factory=button,
    )
    # show_markdown() shows the dialog before returning it. apply_frame() shows it again
    # framed, and does nothing to one that already is.
    apply_frame(dialog)
    apply_scrollbars(dialog.view, handle=SCROLLBAR_HANDLE)
    font = dialog.view.font()
    font.setPointSize(TEXT_POINT_SIZE)
    dialog.view.setFont(font)
    return dialog
