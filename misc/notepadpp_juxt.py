# -*- coding: utf-8 -*-
"""Colour {placeholders} of juxt and broadcast-tmux commands in Notepad++.

A port of the {btmux-vars} highlight layer in dotfiles/common/bash/blerc for the
PythonScript plugin: every {name} and the --name flag and axis references that
belong to it share one colour.  Keep the two in step.

Install: put this file into
%APPDATA%\\Notepad++\\plugins\\Config\\PythonScript\\scripts, import it from the
startup.py there, and set Plugins > Python Script > Configuration >
Initialisation to ATSTARTUP.

Runs on Python 2.7 (PythonScript 2.x) and 3.  The text is handled as UTF-8
bytes mapped one-to-one to characters, so that indexes are Scintilla positions.
"""
import re

TRIGGER = re.compile(r"(?<![A-Za-z0-9_-])(?:juxt|broadcast-tmux)(?![A-Za-z0-9_-])")

# xterm 203 208 178 141 33 205 80 173, as in _ble_btmux_palette.
PALETTE = [(255, 95, 95), (255, 135, 0), (215, 175, 0), (175, 135, 255),
           (0, 135, 255), (255, 95, 175), (95, 215, 215), (215, 135, 95)]
# Notepad++ uses indicator 8 and those from 21 up for itself.
FIRST_INDICATOR = 9
SIZE_LIMIT = 2 * 1024 * 1024


def hash_index(name):
    h = 0
    for c in name:
        h = (h * 31 + ord(c)) % 1000003
    return (h * 2654435761) % 1000003 % len(PALETTE)


def assign_colors(names):
    """Each name starts at its hash and probes to the next unused colour."""
    colors, used = {}, set()
    for name in names:
        if name in colors:
            continue
        i = hash_index(name)
        if len(used) < len(PALETTE):
            while i in used:
                i = (i + 1) % len(PALETTE)
            used.add(i)
        colors[name] = i
    return colors


def placeholder_marks(command):
    """The (start, end, colour) ranges of one command."""
    braces = list(re.finditer(r"\{(?:\*\*)?([A-Za-z_][A-Za-z0-9_]*)\}", command))
    if not braces:
        return []
    colors = assign_colors([m.group(1) for m in braces])
    marks = [(m.start(), m.end(), colors[m.group(1)]) for m in braces]

    for name, color in colors.items():
        flag = "--" + name.replace("_", "-") + "(?![A-Za-z0-9_-])"
        marks += [(m.start(), m.end(), color) for m in re.finditer(flag, command)]

    lists = r"--(?:window-by|zip|axis-h|axis-v|grid)((?:\s+[^\s-]\S*)*)"
    for m in re.finditer(lists, command):
        for word in re.finditer(r"\S+", m.group(1)):
            name = word.group().replace("-", "_")
            if name in colors:
                start = m.start(1)
                marks.append((start + word.start(), start + word.end(), colors[name]))
    return sorted(marks)


def scan_quote(line, quote):
    """The quote still open after `line`, given the one open before it."""
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\" and quote != "'":
            i += 1
        elif quote:
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == "#" and (i == 0 or line[i - 1].isspace()):
            break
        i += 1
    return quote


def continued(line):
    return line.rstrip("\r\n").endswith("\\")


def command_end(lines, first, column):
    """Index of the last line of the command with its keyword at lines[first][column:].

    A trailing backslash or a quote opened after the keyword carries it on, up
    to a blank line.  A quote that never closes (an apostrophe in prose) does
    not: only the backslashes count then.
    """
    end, quote = first, scan_quote(lines[first][column:], None)
    by_backslash = None
    while True:
        if by_backslash is None and not continued(lines[end]):
            by_backslash = end
        if not (continued(lines[end]) or quote):
            return end
        if end + 1 >= len(lines) or not lines[end + 1].strip():
            return by_backslash if quote and by_backslash is not None else end
        end += 1
        quote = scan_quote(lines[end], quote)


def document_marks(text):
    """The (start, end, colour) ranges of every command in `text`."""
    lines = text.splitlines(True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))

    marks, done = [], 0
    for i, line in enumerate(lines):
        keyword = TRIGGER.search(line)
        if i < done or not keyword:
            continue
        start = i
        while start > done and continued(lines[start - 1]):
            start -= 1
        done = command_end(lines, i, keyword.start()) + 1
        base = offsets[start]
        marks += [(base + a, base + b, c)
                  for a, b, c in placeholder_marks(text[base:offsets[done]])]
    return marks


# ---- Notepad++ --------------------------------------------------------------

def install():
    from Npp import (editor, editor1, editor2, notepad, INDICATORSTYLE,
                     NOTIFICATION, SCINTILLANOTIFICATION)

    painted = {}  # view -> the text its indicators were last computed from

    def paint(view, editor):
        if editor.getLength() > SIZE_LIMIT:
            return
        raw = editor.getText()
        if not isinstance(raw, bytes):
            raw = raw.encode("utf-8")
        text = raw if str is bytes else raw.decode("latin-1")
        # Filling indicators raises UPDATEUI again, so stop at unchanged text.
        if painted.get(view) == text:
            return
        painted[view] = text
        for i, color in enumerate(PALETTE):
            indicator = FIRST_INDICATOR + i
            editor.indicSetStyle(indicator, INDICATORSTYLE.TEXTFORE)
            editor.indicSetFore(indicator, color)
            editor.setIndicatorCurrent(indicator)
            editor.indicatorClearRange(0, editor.getLength())
        for start, end, color in document_marks(text):
            editor.setIndicatorCurrent(FIRST_INDICATOR + color)
            editor.indicatorFillRange(start, end - start)

    def repaint(args=None):
        paint(1, editor1)
        paint(2, editor2)

    def switched(args):
        painted.clear()
        repaint()

    # The plugin delivers the events of both views to `editor` alone.
    editor.callback(repaint, [SCINTILLANOTIFICATION.UPDATEUI])
    notepad.callback(switched, [NOTIFICATION.BUFFERACTIVATED])
    repaint()


try:
    import Npp  # noqa: F401 -- only there inside Notepad++
except ImportError:
    pass
else:
    install()
