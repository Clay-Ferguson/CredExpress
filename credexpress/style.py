"""The app's shared look: buttons, fields, the scroll-bar handle and the colors.

Anything used by more than one module lives here. Imports nothing from the package
except `UI_POINT_SIZE`.
"""

from __future__ import annotations

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication, QPushButton
from windowchrome import BUTTON_PRIMARY, button_style

from . import UI_POINT_SIZE

# windowchrome's shared button look (README §16) at this app's text size. PRIMARY is
# the main action of a window, such as Save.
BUTTON_STYLE = button_style(point_size=UI_POINT_SIZE)
PRIMARY_BUTTON_STYLE = button_style(BUTTON_PRIMARY, point_size=UI_POINT_SIZE)

# The scroll bars' handle, pinned to the gray the GTK theme's own scroll bars use, so
# the bar matches the GTK apps beside it. Its thickness is windowchrome's (README §9).
SCROLLBAR_HANDLE = "#777777"


def button(text: str, style: str = BUTTON_STYLE) -> QPushButton:
    """A button in the app's style that Enter presses while it has focus."""
    made = QPushButton(text)
    made.setStyleSheet(style)
    made.setAutoDefault(True)
    return made


def field_background() -> QColor:
    """A background a shade lighter than the theme's default input color.

    Computed from the live application palette (rather than a fixed hex) so it
    lightens relative to whatever the desktop theme's own input background is,
    instead of assuming a light or a dark theme. Queried lazily, when a window is
    built rather than at import time, since no theme is attached to the palette until
    QApplication exists.
    """
    base = QApplication.palette().color(QPalette.ColorRole.Base)
    return base.lighter(130)


def field_border() -> str:
    """A border that contrasts with the field's own background, whichever way that
    has to go. Setting any QSS on a widget opts it out of the style's native border
    too, so this is drawn explicitly rather than left to the theme.

    Lightening is tried first, to match the lightened background, but both
    `lighter()` and `darker()` work in HSV, by scaling the value component, so each is
    a no-op at the end of the scale it is heading toward. On a light theme the Base
    color is already white and lightening returns white again, leaving an outline
    indistinguishable from the field it is supposed to outline; darkening covers that
    case. On a pure black Base (some high-contrast and OLED themes) the value
    component is zero and *neither* direction moves, so the last resort is a fixed
    gray.
    """
    background = field_background()
    lightened = background.lighter(140)
    if lightened != background:
        return lightened.name()
    darkened = background.darker(115)
    if darkened != background:
        return darkened.name()
    return "#2e2e2e"


def field_style(widget: str) -> str:
    """The stylesheet for a text field or list, named by its Qt class.

    The font size is part of it, because a widget with a stylesheet stops inheriting
    the size set on its window. The focused widget is outlined in the theme's
    highlight color, since the explicit border replaces the theme's own focus ring.
    """
    focus = QApplication.palette().color(QPalette.ColorRole.Highlight).name()
    style = (
        f"{widget} {{ font-size: {UI_POINT_SIZE}pt;"
        f" background-color: {field_background().name()};"
        f" border: 1px solid {field_border()}; }}"
        f" {widget}:focus {{ border-color: {focus}; }}"
    )
    if widget == "QLineEdit":
        return f"{style} QLineEdit {{ padding: 6px 8px; }}"
    return f"{style} {widget}::item {{ padding: 4px 6px; }}"
