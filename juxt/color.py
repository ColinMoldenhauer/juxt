"""Parsing the colours `:background` and `appearance.background` accept.

No Qt here: the settings are also read by the shell completion helper.
"""

from __future__ import annotations

import re

RGBA = tuple[int, int, int, int]

# Words that mean "no colour of my own": the theme's canvas colour.
DEFAULT_WORDS = ("default", "theme", "reset")

COLOR_FORMATS = "#RRGGBB[AA] | #RGB[A] | R G B [A] | default  (# optional)"

_HEX_RE = re.compile(r"#?([0-9a-f]+)")
_FUNC_RE = re.compile(r"rgba?\s*\((.*)\)")


def parse_color(text: str) -> RGBA | None:
    """*text* as `(r, g, b, a)`, each 0-255, or None for the theme's colour.

    Accepts hex with or without `#` (3, 4, 6 or 8 digits, alpha last, as in
    CSS) and 3 or 4 numbers separated by blanks or commas, optionally wrapped
    in `rgb(...)` / `rgba(...)`.  Alpha is 0-255, a fraction written with a
    point (`0.5`), or a percentage.  Raises ValueError for anything else.
    """
    word = text.strip().lower()
    if word in DEFAULT_WORDS:
        return None
    error = ValueError(f"invalid colour {text.strip()!r}  ({COLOR_FORMATS})")
    func = _FUNC_RE.fullmatch(word)
    parts = [p for p in re.split(r"[\s,]+", func.group(1) if func else word) if p]
    if len(parts) == 1 and not func:
        m = _HEX_RE.fullmatch(parts[0])
        if not m or len(m.group(1)) not in (3, 4, 6, 8):
            raise error
        digits = m.group(1)
        if len(digits) < 6:
            digits = "".join(c * 2 for c in digits)
        channels = [int(digits[i:i + 2], 16) for i in range(0, len(digits), 2)]
    elif len(parts) in (3, 4):
        try:
            channels = [int(p) for p in parts[:3]]
            if len(parts) == 4:
                channels.append(_alpha(parts[3]))
        except ValueError:
            raise error from None
    else:
        raise error
    if not all(0 <= c <= 255 for c in channels):
        raise error
    if len(channels) == 3:
        channels.append(255)
    return tuple(channels)


def _alpha(text: str) -> int:
    if text.endswith("%"):
        return round(float(text[:-1]) * 255 / 100)
    if "." in text:
        value = float(text)
        if not 0 <= value <= 1:
            raise ValueError(text)
        return round(value * 255)
    return int(text)


def format_color(rgba: RGBA | None) -> str:
    """The canonical spelling: `#rrggbb`, `#rrggbbaa` or `default`."""
    if rgba is None:
        return "default"
    r, g, b, a = rgba
    return f"#{r:02x}{g:02x}{b:02x}" + ("" if a == 255 else f"{a:02x}")


def blend(rgba: RGBA, under: str) -> str:
    """*rgba* laid over the opaque colour *under* (`#rrggbb`), as `#rrggbb`."""
    r, g, b, a = rgba
    base = parse_color(under)
    mixed = (round((c * a + u * (255 - a)) / 255) for c, u in zip((r, g, b), base))
    return "#" + "".join(f"{c:02x}" for c in mixed)
