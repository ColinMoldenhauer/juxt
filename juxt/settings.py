from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .color import format_color, parse_color
from .theme import parse_theme_setting

log = logging.getLogger(__name__)

SETTINGS_PATH = Path.home() / ".juxt" / "settings.yaml"
GRAPHS_DIR = SETTINGS_PATH.parent / "graphs"   # graphs read off plots, per pattern

# ── highlight format ──────────────────────────────────────────────────────────

DEFAULT_HIGHLIGHT = "accent:{}"
DEFAULT_HIGHLIGHT_CANDIDATES = "accent:[{}]"

# The defaults before themes existed, still written in most settings files
# because juxt wrote them there itself.  They read as the theme accent, so an
# untouched file looks right on a light theme too.
_LEGACY_DEFAULTS = {"#6af:{}": DEFAULT_HIGHLIGHT, "#6af:[{}]": DEFAULT_HIGHLIGHT_CANDIDATES}

_STYLE_FLAGS = ("bold", "italic", "underline")
_RAW_MARKERS = ("html", "raw")
_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_COLOR_NAME_RE = re.compile(r"^[a-zA-Z]+$")
_SPEC_RE = re.compile(r"^(?:(?P<style>[^:{}]*):)?(?P<template>.*\{\}.*)$", re.S)


@dataclass(frozen=True)
class Highlight:
    """Parsed `[style:]template` highlight spec; `{}` stands for the value."""

    spec: str = DEFAULT_HIGHLIGHT
    color: str | None = None
    bold: bool = False
    italic: bool = False
    underline: bool = False
    prefix: str = ""
    suffix: str = ""
    raw: str | None = None   # verbatim rich-text template (escape hatch)


def _parse_highlight(spec: str) -> Highlight | None:
    """Parse one spec, or return None if it is malformed."""
    spec = _LEGACY_DEFAULTS.get(spec, spec)
    if "{}" not in spec:
        return None
    m = _SPEC_RE.match(spec)
    if m is None:
        return None
    style, template = m.group("style"), m.group("template")
    tokens = (style or "").split()
    if any(t.lower() in _RAW_MARKERS for t in tokens):
        # "html:" marks the rest as rich text to be used verbatim.
        return Highlight(spec=spec, raw=template)
    color: str | None = None
    flags: set[str] = set()
    for tok in tokens:
        low = tok.lower()
        if low in _STYLE_FLAGS:
            flags.add(low)
        elif _HEX_RE.match(tok) or _COLOR_NAME_RE.match(tok):
            color = color or tok
        else:
            # Not a style at all: the colon belonged to the template.
            log.warning("Unrecognised highlight style %r in %r; "
                        "treating the whole spec as a template", tok, spec)
            style, template, color, flags = "", spec, None, set()
            break
    prefix, suffix = template.split("{}", 1)
    return Highlight(
        spec=spec, color=color,
        bold="bold" in flags, italic="italic" in flags,
        underline="underline" in flags,
        prefix=prefix, suffix=suffix,
    )


def parse_highlight(spec: str, fallback: str = DEFAULT_HIGHLIGHT) -> Highlight:
    """Parse a highlight spec, falling back to *fallback* when it is malformed."""
    hl = _parse_highlight(str(spec))
    if hl is None:
        log.warning("Invalid highlight format %r (missing {} placeholder); "
                    "using %r instead", spec, fallback)
        hl = _parse_highlight(fallback) or Highlight()
    return hl

def _render_placeholders_section() -> str:
    """The placeholders block, written from the shapes juxt ships with.

    The defaults live in the user's settings file rather than in the code, so
    they can be seen and changed; this keeps the two from drifting apart.
    """
    from .complete import BUILTIN_SHAPES

    lines = []
    for name, values in BUILTIN_SHAPES.items():
        rendered = ", ".join(values)
        lines.append(f"  {name}: [{rendered}]" if len(values) > 1
                     else f"  {name}: {rendered}")
    lines.append("  # orbit: 'o\\d{5}'      # a regular expression works too")
    return _PLACEHOLDERS_HEADER + "\n".join(lines) + "\n"


_PLACEHOLDERS_HEADER = """
# Placeholder value shapes used by Tab completion.
# A placeholder whose name is listed here is completed only as far as the value
# it stands for: with `date` known, `plots/{date}<TAB>` stops at the end of the
# date (e.g. `{date}_`) instead of swallowing whatever the filenames share
# after it.  Only what stands here counts, so an entry you delete stops
# applying.
# A value is either a date-style shorthand (yyyy yy mm dd hh ss and
# separators), a regular expression, or a list of alternatives.
placeholders:
"""

_PLACEHOLDERS_SECTION = _render_placeholders_section()


_TEMPLATE = """\
# juxt user settings
# Edit this file and restart juxt for changes to take effect.
# All fields are optional; omitted fields fall back to the defaults shown here.

# Colour theme of the viewer, sidebars, status bar and dialogues.
# auto follows the operating system, switching along with it while juxt runs;
# dark or light pins one.  :theme switches for the current session only.
# background is the colour behind the image: default follows the theme, or
# give "#RRGGBB[AA]" or "R, G, B[, A]".  Quote it, as YAML reads a bare # as a
# comment.  :background changes it for the current session only.
appearance:
  theme: auto       # auto | dark | light
  background: default

# Seek / value-picker behaviour
seek:
  greedy: true      # auto-confirm when exactly one candidate remains
                    # set to false to always require Enter
  fuzzy: true       # match typed characters anywhere in order, so "smp" finds
                    # "SMAP"; set to false for strict prefix matching

# Display options used in the axis-detection dialogue
display:
  max_vals: 3       # max values shown inline in the path preview  (e.g. {AM|PM|…})
  max_vals_display: 10  # max values listed per axis in the naming dialogue

# How the current selection is highlighted.  One format string per context:
#
#     [style:]template        {} is replaced by the value
#
#   style     a colour (#6af, #66aaff, a CSS colour name, or "accent" for
#             the theme's accent colour) plus any of bold  italic
#             underline, separated by spaces.  Omit the whole "style:" part
#             to leave the colour untouched.
#   template  free text around {}, e.g. "{}"  "[{}]"  "» {} «"
#
# Delimiters are inserted literally, so "<{}>" shows angle brackets.  For
# anything the two fields above cannot express, prefix the spec with "html:"
# and write rich text yourself:
#     'html:<span style="background:#334">[{}]</span>'
# Invalid specs are logged and ignored.
highlight:
  selected: "accent:{}"     # current value in the info sidebar / last-moved axis
  candidates: "accent:[{}]" # highlighted entry in status-bar candidate lists

# Modifier roles on axis keys (tap and pin modes).
# Default:  Ctrl+letter  opens the value picker
#           Shift+letter steps backward on that axis (tap only)
# swap: true exchanges the two, so Shift+letter opens the picker and
# Ctrl+letter steps backward.
modifiers:
  swap: false

# Navigation over incomplete datacubes.
# skip_missing: true makes the arrow and letter keys jump over combinations
# whose file does not exist instead of showing the MISSING placeholder.
navigation:
  skip_missing: false

# Loading images.  Files are read and decoded in parallel, and downloads of
# a remote (SSH) session are kept on disk, so the next session only fetches
# the files that changed on the server.
loading:
  threads: 0                # images loaded at once; 0 = automatic (CPUs, at most 8)
  remote_cache_days: 7      # drop downloads unused this long; 0 = keep none

# What :pattern does with the values picked for axes the new pattern keeps
# (placeholders of the same name), e.g. a subset from --subset-interactive:
#   smart   keep them; if the new pattern finds values the old one did not
#           have on disk, open the value picker to tick which to load
#   keep    pin those axes to their current values; only new placeholders
#           are scanned (anything left out stays on offer in :values)
#   ignore  scan the disk afresh for every axis
#   gui     ask keep or ignore in a dialogue, with the image count of each
#   cli     ask the same in the status bar
# ":pattern PATH --keep-subset" or "--ignore-subset" overrides this once.
pattern:
  subset: smart

# Tab completion of the juxt command line: the order of the options offered
# for `--<Tab>`.
#   grouped       the template's --NAME pins first, then the options in the
#                 groups of `juxt --help`; the --no-X negations wait until
#                 `--n` is typed, and a bare `-` lists the short options only
#   alphabetical  every option in one alphabetical list
completion:
  order: grouped

# How an axis' values are laid out in the info sidebar.
# Values are packed into rows, joined by "separator"; a value never breaks
# across lines (one too long for a row is cut with an ellipsis). Once any
# value on the axis contains a space or is longer than "list_larger_than"
# characters, the axis starts out as one value per row instead. Clicking an
# axis name in the sidebar flips that axis between the two layouts.
sidebar:
  value_list:
    separator: "  "         # inserted between values on the same line
    list_larger_than: 20    # length (in characters) that triggers one-per-line
  dim_missing: true         # mark values with no file for the current position
  missing_style: dim        # how to mark them: dim | strikethrough
  copy: selected            # Ctrl+C copies selected sidebar text: selected | off
  open: true                # start with the info sidebar open (--info / --no-info override)

# Key bindings — map a key chord to an action name.
# Action names match any :command (fit, zoom, fullscreen, reload, …) plus the
# UI toggles: toggle-statusbar  toggle-info  toggle-keys
# Modifiers: Ctrl  Shift  Alt  Meta
# Keys: any letter, Return, Escape, Space, Tab, Backspace, Delete,
#       Home, End, Left, Right, Up, Down, F1–F12, 0–9
#
# Conflict warning: bare letters (e.g. H) shadow seek mode for all letters,
# and tap/pin mode for any letter that is an axis key.  Ctrl+letter and
# Shift+letter axis keys shadow tap/pin in the same way.
# juxt logs a warning and flashes a notice when conflicts are detected.
keybindings:
  Ctrl+Shift+H: toggle-statusbar   # toggle the status bar
  Ctrl+Shift+I: toggle-info        # toggle the info sidebar
  Ctrl+Shift+G: grid-dialog        # open the grid builder dialogue
  Ctrl+Shift+C: copy-path          # copy the current image path to the clipboard
  Ctrl+Shift+K: toggle-keys        # toggle the keyboard shortcut sidebar
  Ctrl+Shift+X: crosshair          # toggle the crosshair through the cursor
  # F11: fullscreen                # example: bind F11 to fullscreen
""" + _PLACEHOLDERS_SECTION

_SECTION_TEMPLATES: dict[str, str] = {
    "appearance": """
# Colour theme of the viewer, sidebars, status bar and dialogues.
# auto follows the operating system, switching along with it while juxt runs;
# dark or light pins one.  :theme switches for the current session only.
# background is the colour behind the image: default follows the theme, or
# give "#RRGGBB[AA]" or "R, G, B[, A]".  Quote it, as YAML reads a bare # as a
# comment.  :background changes it for the current session only.
appearance:
  theme: auto       # auto | dark | light
  background: default
""",
    "seek": """
# Seek / value-picker behaviour
seek:
  greedy: true      # auto-confirm when exactly one candidate remains (false = require Enter)
  fuzzy: true       # subsequence matching ("smp" finds "SMAP"); false = strict prefix
""",
    "display": """
# Display options used in the axis-detection dialogue
display:
  max_vals: 3       # max values shown inline in the path preview  (e.g. {AM|PM|…})
  max_vals_display: 10  # max values listed per axis in the naming dialogue
""",
    "highlight": """
# How the current selection is highlighted.  One format string per context:
#     [style:]template        {} is replaced by the value
#   style     a colour (#6af, a CSS name or "accent") plus any of bold italic underline
#   template  free text around {}, e.g. "{}"  "[{}]"  "» {} «"
# Prefix with "html:" to write the rich text yourself, e.g.
#     'html:<span style="background:#334">[{}]</span>' 
highlight:
  selected: "accent:{}"     # current value in the info sidebar / last-moved axis
  candidates: "accent:[{}]" # highlighted entry in status-bar candidate lists
""",
    "modifiers": """
# Modifier roles on axis keys (tap and pin modes).
# Default:  Ctrl+letter  opens the value picker
#           Shift+letter steps backward on that axis (tap only)
# swap: true exchanges the two, so Shift+letter opens the picker and
# Ctrl+letter steps backward.
modifiers:
  swap: false
""",
    "navigation": """
# Navigation over incomplete datacubes.
# skip_missing: true makes the arrow and letter keys jump over combinations
# whose file does not exist instead of showing the MISSING placeholder.
navigation:
  skip_missing: false
""",
    "loading": """
# Loading images.  Files are read and decoded in parallel, and downloads of
# a remote (SSH) session are kept on disk, so the next session only fetches
# the files that changed on the server.
loading:
  threads: 0                # images loaded at once; 0 = automatic (CPUs, at most 8)
  remote_cache_days: 7      # drop downloads unused this long; 0 = keep none
""",
    "completion": """

# Tab completion of the juxt command line: the order of the options offered
# for `--<Tab>`.
#   grouped       the template's --NAME pins first, then the options in the
#                 groups of `juxt --help`; the --no-X negations wait until
#                 `--n` is typed, and a bare `-` lists the short options only
#   alphabetical  every option in one alphabetical list
completion:
  order: grouped
""",
    "pattern": """
# What :pattern does with the values picked for axes the new pattern keeps
# (placeholders of the same name), e.g. a subset from --subset-interactive:
#   smart   keep them; if the new pattern finds values the old one did not
#           have on disk, open the value picker to tick which to load
#   keep    pin those axes to their current values; only new placeholders
#           are scanned (anything left out stays on offer in :values)
#   ignore  scan the disk afresh for every axis
#   gui     ask keep or ignore in a dialogue, with the image count of each
#   cli     ask the same in the status bar
# ":pattern PATH --keep-subset" or "--ignore-subset" overrides this once.
pattern:
  subset: smart
""",
    "sidebar": """
# How an axis' values are laid out in the info sidebar.
# Values are packed into rows, joined by "separator"; a value never breaks
# across lines (one too long for a row is cut with an ellipsis). Once any
# value on the axis contains a space or is longer than "list_larger_than"
# characters, the axis starts out as one value per row instead. Clicking an
# axis name in the sidebar flips that axis between the two layouts.
sidebar:
  value_list:
    separator: "  "         # inserted between values on the same line
    list_larger_than: 20    # length (in characters) that triggers one-per-line
  dim_missing: true         # mark values with no file for the current position
  missing_style: dim        # how to mark them: dim | strikethrough
  copy: selected            # Ctrl+C copies selected sidebar text: selected | off
  open: true                # start with the info sidebar open (--info / --no-info override)
""",
    "placeholders": _PLACEHOLDERS_SECTION,
    "keybindings": """
# Key bindings — map a key chord to an action name.
# Action names match any :command plus: toggle-statusbar  toggle-info  toggle-keys
# Modifiers: Ctrl  Shift  Alt  Meta
# Keys: any letter, Return, Escape, Space, Tab, Backspace, Delete,
#       Home, End, Left, Right, Up, Down, F1–F12, 0–9
# Warning: bare letters shadow seek mode; bare/Ctrl/Shift+letter axis keys
# also shadow tap/pin mode.  juxt warns on startup and settings reload.
keybindings:
  Ctrl+Shift+H: toggle-statusbar
  Ctrl+Shift+I: toggle-info
  Ctrl+Shift+G: grid-dialog
  Ctrl+Shift+C: copy-path
  Ctrl+Shift+K: toggle-keys
  Ctrl+Shift+X: crosshair
  # F11: fullscreen
""",
}

_EXPECTED_SECTIONS = set(_SECTION_TEMPLATES)

_DEFAULT_KEYBINDINGS: dict[str, str] = {
    "Ctrl+Shift+H": "toggle-statusbar",
    "Ctrl+Shift+I": "toggle-info",
    "Ctrl+Shift+G": "grid-dialog",
    "Ctrl+Shift+C": "copy-path",
    "Ctrl+Shift+K": "toggle-keys",
    "Ctrl+Shift+X": "crosshair",
}


@dataclass
class Settings:
    seek_greedy: bool = True
    seek_fuzzy: bool = True
    swap_modifiers: bool = False
    skip_missing: bool = False
    dim_missing: bool = True
    missing_style: str = "dim"
    sidebar_copy: str = "selected"
    sidebar_open: bool = True
    pattern_subset: str = "smart"
    completion_order: str = "grouped"
    loading_threads: int = 0
    remote_cache_days: float = 7.0
    max_vals: int = 3
    max_vals_display: int = 10
    highlight: Highlight = field(
        default_factory=lambda: parse_highlight(DEFAULT_HIGHLIGHT)
    )
    highlight_candidates: Highlight = field(
        default_factory=lambda: parse_highlight(DEFAULT_HIGHLIGHT_CANDIDATES)
    )
    keybindings: dict[str, str] = field(
        default_factory=lambda: dict(_DEFAULT_KEYBINDINGS)
    )
    placeholders: dict[str, object] = field(default_factory=dict)
    sidebar_separator: str = "  "
    sidebar_list_larger_than: int = 20
    theme: str = "auto"
    background: str = "default"


def _parse_background(value: object) -> str:
    """Normalise `appearance.background` to `default`, `#rrggbb` or `#rrggbbaa`."""
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    if isinstance(value, str):
        try:
            return format_color(parse_color(value))
        except ValueError as e:
            log.warning("appearance.background: %s; using default", e)
    elif value is not None:
        # YAML read an unquoted hex colour as a number; its digits are lost.
        log.warning('appearance.background: put %r in quotes, e.g. "#202020"; '
                    "using default", value)
    return "default"


_PATTERN_SUBSET_MODES = ("smart", "keep", "ignore", "gui", "cli")


def _parse_pattern_subset(value: object) -> str:
    """Normalise `pattern.subset` to one of smart, keep, ignore, gui, cli."""
    mode = str(value).strip().lower()
    if mode in _PATTERN_SUBSET_MODES:
        return mode
    log.warning("Invalid pattern.subset %r (expected %s); using smart",
                value, " | ".join(_PATTERN_SUBSET_MODES))
    return "smart"


COMPLETION_ORDERS = ("grouped", "alphabetical")


def _parse_completion_order(value: object) -> str:
    """Normalise `completion.order` to one of `COMPLETION_ORDERS`."""
    word = str(value).strip().lower()
    if word in COMPLETION_ORDERS:
        return word
    log.warning("Invalid completion.order %r (expected %s); using grouped",
                value, " or ".join(COMPLETION_ORDERS))
    return "grouped"


def _parse_sidebar_copy(value: object) -> str:
    """Normalise `sidebar.copy` to "selected" or "off".

    YAML reads an unquoted `off` as the boolean False (and `on` as True), so
    the booleans are accepted as the words they were meant to be.
    """
    if value is False:
        return "off"
    if value is True:
        return "selected"
    word = str(value).strip().lower()
    if word in ("selected", "off"):
        return word
    log.warning("Invalid sidebar.copy %r (expected selected or off); using selected", value)
    return "selected"


MISSING_STYLES = ("dim", "strikethrough")


def _parse_missing_style(value: object) -> str:
    """Normalise `sidebar.missing_style` to one of `MISSING_STYLES`.

    "strikethrough" draws the line through the value as well as dimming it,
    so a gap reads as unavailable rather than merely quiet.
    """
    word = str(value).strip().lower()
    aliases = {"strike": "strikethrough", "line-through": "strikethrough", "struck": "strikethrough"}
    word = aliases.get(word, word)
    if word in MISSING_STYLES:
        return word
    log.warning("Invalid sidebar.missing_style %r (expected %s); using dim",
                value, " or ".join(MISSING_STYLES))
    return "dim"


def _write_missing_sections(path: Path, missing: set[str]) -> None:
    """Append commented blocks for any missing sections to an existing file."""
    additions = "".join(_SECTION_TEMPLATES[s] for s in sorted(missing))
    with open(path, "a", encoding="utf-8") as f:
        f.write(additions)
    log.info("Added missing settings sections to %s: %s", path, sorted(missing))


def load_settings(path: Path = SETTINGS_PATH, write: bool = True) -> Settings:
    """Read the user settings.

    With *write* false the file is only read, never created or extended, which
    is what the shell completion helper wants: it runs on every Tab press.
    """
    if not path.exists():
        if write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_TEMPLATE, encoding="utf-8")
            log.info("Created default settings file at %s", path)
        return Settings()
    try:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        s = Settings()
        appearance = data.get("appearance") or {}
        if isinstance(appearance, dict) and "theme" in appearance:
            s.theme = parse_theme_setting(appearance["theme"])
        if isinstance(appearance, dict) and "background" in appearance:
            s.background = _parse_background(appearance["background"])
        seek = data.get("seek") or {}
        if isinstance(seek, dict):
            if "greedy" in seek:
                s.seek_greedy = bool(seek["greedy"])
            if "fuzzy" in seek:
                s.seek_fuzzy = bool(seek["fuzzy"])
        display = data.get("display") or {}
        if isinstance(display, dict):
            if "max_vals" in display:
                s.max_vals = int(display["max_vals"])
            if "max_vals_display" in display:
                s.max_vals_display = int(display["max_vals_display"])
        modifiers = data.get("modifiers") or {}
        if isinstance(modifiers, dict) and "swap" in modifiers:
            s.swap_modifiers = bool(modifiers["swap"])
        navigation = data.get("navigation") or {}
        if isinstance(navigation, dict) and "skip_missing" in navigation:
            s.skip_missing = bool(navigation["skip_missing"])
        hl = data.get("highlight")
        if isinstance(hl, str):          # one string sets both contexts
            s.highlight = parse_highlight(hl)
            s.highlight_candidates = parse_highlight(hl)
        elif isinstance(hl, dict):
            if hl.get("selected") is not None:
                s.highlight = parse_highlight(hl["selected"], DEFAULT_HIGHLIGHT)
            if hl.get("candidates") is not None:
                s.highlight_candidates = parse_highlight(
                    hl["candidates"], DEFAULT_HIGHLIGHT_CANDIDATES
                )
        loading = data.get("loading") or {}
        if isinstance(loading, dict):
            if "threads" in loading:
                s.loading_threads = max(0, int(loading["threads"]))
            if "remote_cache_days" in loading:
                s.remote_cache_days = max(0.0, float(loading["remote_cache_days"]))
        pattern = data.get("pattern") or {}
        if isinstance(pattern, dict) and "subset" in pattern:
            s.pattern_subset = _parse_pattern_subset(pattern["subset"])
        completion = data.get("completion") or {}
        if isinstance(completion, dict) and "order" in completion:
            s.completion_order = _parse_completion_order(completion["order"])
        sidebar = data.get("sidebar") or {}
        if isinstance(sidebar, dict):
            value_list = sidebar.get("value_list") or {}
            if isinstance(value_list, dict):
                if "separator" in value_list:
                    s.sidebar_separator = str(value_list["separator"])
                if "list_larger_than" in value_list:
                    s.sidebar_list_larger_than = int(value_list["list_larger_than"])
            if "dim_missing" in sidebar:
                s.dim_missing = bool(sidebar["dim_missing"])
            if "missing_style" in sidebar:
                s.missing_style = _parse_missing_style(sidebar["missing_style"])
            if "open" in sidebar:
                s.sidebar_open = bool(sidebar["open"])
            if "copy" in sidebar:
                s.sidebar_copy = _parse_sidebar_copy(sidebar["copy"])
        kb = data.get("keybindings") or {}
        if isinstance(kb, dict):
            s.keybindings = {**_DEFAULT_KEYBINDINGS, **{str(k): str(v) for k, v in kb.items()}}
        ph = data.get("placeholders") or {}
        if isinstance(ph, dict):
            # Values stay as written: a shorthand, a regex, or a list of either.
            s.placeholders = {str(k): v for k, v in ph.items()}
        log.debug("Loaded settings from %s: %s", path, s)
        missing = _EXPECTED_SECTIONS - data.keys()
        if write and missing:
            _write_missing_sections(path, missing)
        return s
    except Exception as e:
        log.warning("Could not load settings from %s: %s", path, e)
        return Settings()


def ensure_settings_file(path: Path = SETTINGS_PATH) -> Path:
    """Ensure the settings file exists, creating it with defaults if needed."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_TEMPLATE, encoding="utf-8")
        log.info("Created default settings file at %s", path)
    return path
