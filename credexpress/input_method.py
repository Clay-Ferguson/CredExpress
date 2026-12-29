"""What input methods may know about the fields that hold secrets.

An input method turns key presses into text, for accents or Chinese for example. To
help it, Qt also tells it what the focused field already contains, and on GNOME that
goes to two other programs, GNOME Shell and IBus. Tried without this module, they were
sent the whole master password, and in the editor the line the cursor was in. Setting
ImhSensitiveData doesn't prevent that; it only asks them not to learn from it.

So these fields say that they are empty. Typing with an input method still works. What
it loses is suggestions based on the text around the cursor.
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt

SENSITIVE = Qt.InputMethodHint.ImhSensitiveData | Qt.InputMethodHint.ImhNoPredictiveText

_Query = Qt.InputMethodQuery
# What a field's inputMethodQuery() must return, without asking Qt, for each query that
# would give away its text.
HIDDEN: dict[Qt.InputMethodQuery, Any] = {
    _Query.ImSurroundingText: "",
    _Query.ImTextBeforeCursor: "",
    _Query.ImTextAfterCursor: "",
    _Query.ImCurrentSelection: "",
    # Positions in that text.
    _Query.ImCursorPosition: 0,
    _Query.ImAnchorPosition: 0,
    _Query.ImAbsolutePosition: 0,
}
