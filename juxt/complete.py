"""Placeholder-aware path completion for the juxt command line.

The argument of `:pattern` is a *template*, not a plain path: any path
component may be a `{placeholder}` standing in for an axis.  Completion
therefore treats every placeholder as a wildcard, so a template can be built
top-down — type `plots/{sensor}/` and Tab keeps completing below it — instead
of completing one concrete path first and deleting the parts that should vary.

Everything here is pure (no Qt, no viewer state): directory listings arrive
through a `listdir(path) -> [(name, is_dir), ...]` callback so the same code
serves the local filesystem and an open SFTP session.

The bottom of the module is the `juxt-complete` helper command, which gives the
`juxt` shell command the same completion at the bash/zsh prompt.
"""
from __future__ import annotations

import contextlib
import fnmatch
import html as _html
import os
import re
import shlex
import signal
import stat as _stat
import threading
from dataclasses import dataclass, field

from . import theme as _theme

# A placeholder is either named — {sensor} — or anonymous — {} — which is
# given a generated name when the pattern is applied.  A name may hold anything
# but braces and a path separator, so date shorthands like {yyyy-mm-dd} count.
PLACEHOLDER_RE = re.compile(r"\{[^{}/]*\}")
PLACEHOLDER_NAME_RE = re.compile(r"\{([^{}/]+)\}")
_PLACEHOLDER_SPLIT_RE = re.compile(r"\{([^{}/]*)\}")

CARET = "▌"  # the status bar caret, which may sit inside a placeholder
_HIGHLIGHT_RE = re.compile(r"\{[^{}/]*\}|\{[^{}/]*$")

# Cycled per placeholder, in order of appearance.  This is the dark theme's
# set; what is painted follows the active theme.
PLACEHOLDER_COLORS = _theme.DARK.placeholders

_DELIMS = "_-. "

# A placeholder whose name has a known value shape is completed only as far as
# the value it stands for, so `{date}` followed by Tab stops at the end of the
# date instead of swallowing whatever the filenames happen to share after it.
#
# These are the shapes juxt ships with, but nothing here is applied on its own:
# they are written into ~/.juxt/settings.yaml, so what completion knows is what
# the user can see, edit and remove.
BUILTIN_SHAPES: dict[str, list[str]] = {
    "date":     ["yyyy-mm-dd", "yyyy_mm_dd", "yyyymmdd"],
    "datetime": ["yyyy-mm-ddThh:mm:ss", "yyyy-mm-dd_hhmmss", "yyyymmdd_hhmmss"],
    "time":     ["hh:mm:ss", "hh-mm-ss", "hhmmss"],
    "year":     ["yyyy"],
    "month":    ["mm"],
    "day":      ["dd"],
    "doy":      ["ddd"],
}

# Date-style shorthands, longest first so yyyy wins over yy.  T is a separator
# so that ISO timestamps can be written the way they read.
_SHORTHAND_TOKENS = [
    ("yyyy", r"\d{4}"), ("ddd", r"\d{3}"), ("yy", r"\d{2}"),
    ("mm", r"\d{2}"), ("dd", r"\d{2}"), ("hh", r"\d{2}"), ("ss", r"\d{2}"),
]
_SHORTHAND_SEPS = "-_.:t "

_shape_cache: dict[str, str] | None = None
_MAX_DIRS = 64      # cap on the fan-out of a wildcard directory component
_MAX_MATCHES = 24   # cap on candidates listed in the status bar


@dataclass
class Completion:
    """Text to insert at the caret, plus the candidates to show."""
    append: str = ""
    matches: list[str] = field(default_factory=list)


def has_placeholder(text: str) -> bool:
    return PLACEHOLDER_RE.search(text) is not None


def shorthand_shape(name: str) -> str | None:
    """Turn a date-style shorthand such as `yyyy-mm-dd` into a value regex.

    Returns None when *name* is not a shorthand, e.g. `sensor` or a regex the
    user wrote by hand.
    """
    out: list[str] = []
    text = name.lower()
    i = 0
    matched_token = False
    while i < len(text):
        for token, pattern in _SHORTHAND_TOKENS:
            if text.startswith(token, i):
                out.append(pattern)
                i += len(token)
                matched_token = True
                break
        else:
            if text[i] not in _SHORTHAND_SEPS:
                return None
            # ISO timestamps are written 2024-03-15T12:00:00 as often as with
            # a lowercase t, so accept either.
            out.append("[Tt]" if text[i] == "t" else re.escape(text[i]))
            i += 1
    return "".join(out) if matched_token else None


def shape_from_setting(value) -> str | None:
    """Read one settings entry: a shorthand, a regex, or a list of either."""
    values = value if isinstance(value, (list, tuple)) else [value]
    parts = [shorthand_shape(str(v)) or str(v) for v in values if str(v)]
    if not parts:
        return None
    return parts[0] if len(parts) == 1 else "|".join(f"(?:{p})" for p in parts)


def placeholder_shapes() -> dict[str, str]:
    """The value shapes configured in ~/.juxt/settings.yaml.

    Nothing is assumed when the file says nothing: the defaults juxt ships
    live in that file, where they can be edited or removed.
    """
    global _shape_cache
    if _shape_cache is None:
        shapes: dict[str, str] = {}
        try:
            from .settings import SETTINGS_PATH, load_settings
            # Read only: this also runs from the shell helper, on every Tab.
            for name, value in load_settings(SETTINGS_PATH, write=False).placeholders.items():
                shape = shape_from_setting(value)
                if shape:
                    shapes[str(name).lower()] = shape
        except Exception:
            pass  # a broken settings file must not break completion
        _shape_cache = shapes
    return _shape_cache


def reset_placeholder_shapes() -> None:
    """Drop the cached shapes so the next completion re-reads the settings."""
    global _shape_cache
    _shape_cache = None


_order_cache: str | None = None


def completion_order() -> str:
    """`completion.order` of ~/.juxt/settings.yaml: "grouped" or "alphabetical"."""
    global _order_cache
    if _order_cache is None:
        order = "grouped"
        try:
            from .settings import SETTINGS_PATH, load_settings
            order = load_settings(SETTINGS_PATH, write=False).completion_order
        except Exception:
            pass  # a broken settings file must not break completion
        _order_cache = order
    return _order_cache


def reset_completion_settings() -> None:
    """Drop everything cached from the settings (shapes and order)."""
    global _order_cache
    reset_placeholder_shapes()
    _order_cache = None


def shape_for(name: str, shapes: dict[str, str] | None = None) -> str | None:
    """The value shape for a placeholder name, or None when it is unknown."""
    if shapes is None:
        shapes = placeholder_shapes()
    return shapes.get(name.lower()) or shorthand_shape(name)


def expand_home(path: str) -> str:
    """*path* with a leading `~` or `~user` replaced by that home directory.

    Placeholders and wildcards pass through untouched, and so does anything
    that does not start with `~` -- a remote `host:/path` never does.  A `~`
    naming no known user is left as typed.  Windows has no such lookup (it
    would turn `~name` into a sibling of the home directory whether or not
    that user exists), so there only `~`, `~/` and `~\\` are expanded.
    """
    if not path.startswith("~"):
        return path
    if os.name == "nt" and path[1:2] not in ("", "/", "\\"):
        return path
    return os.path.expanduser(path)


def normalize_template(template: str) -> str:
    """Give every anonymous `{}` placeholder a generated axis name.

    `plots/{}/{date}.png` → `plots/{axis_1}/{date}.png`.  Generated names skip
    any name already used in the template.
    """
    taken = set(PLACEHOLDER_NAME_RE.findall(template))
    counter = 0

    def _name(_m):
        nonlocal counter
        while True:
            counter += 1
            name = f"axis_{counter}"
            if name not in taken:
                taken.add(name)
                return f"{{{name}}}"

    return re.sub(r"\{\}", _name, template)


def placeholder_spans(text: str) -> list[tuple[int, int, str]]:
    """Each placeholder's `(start, end, colour)` in *text*, cycling the
    active theme's palette."""
    colors = _theme.current().placeholders
    return [
        (m.start(), m.end(), colors[i % len(colors)])
        for i, m in enumerate(_HIGHLIGHT_RE.finditer(text))
    ]


def placeholder_html(text: str) -> str:
    """Render *text* as rich text with each placeholder in its own colour."""
    def esc(s: str) -> str:
        return _html.escape(s).replace(" ", "&nbsp;")

    out: list[str] = []
    last = 0
    for start, end, colour in placeholder_spans(text):
        out.append(esc(text[last:start]))
        out.append(f'<span style="color:{colour}">{esc(text[start:end])}</span>')
        last = end
    out.append(esc(text[last:]))
    return "".join(out)


# ── completion ───────────────────────────────────────────────────────────────

def complete_placeholder_name(prefix: str, axis_names) -> Completion | None:
    """Complete an unclosed `{name` against the current axis names.

    Returns None when the caret is not inside a placeholder being typed, so the
    caller can fall through to path completion.
    """
    open_brace = prefix.rfind("{")
    if open_brace < 0:
        return None
    frag = prefix[open_brace + 1:]
    if not re.fullmatch(r"[^{}/]*", frag):
        return None
    cands = [n for n in axis_names if n.startswith(frag)]
    if not cands:
        return None
    if len(cands) == 1:
        return Completion(cands[0][len(frag):] + "}")
    lcp = os.path.commonprefix(cands)
    return Completion(lcp[len(frag):], [f"{{{n}}}" for n in cands])


def _match_entries(prefix: str, listdir, sep: str):
    """Return `(tail, [(name, is_dir, rest), ...], shaped)` for the last component.

    *rest* is the part of the filename beyond what was typed — the text a
    completion would insert — and *shaped* says the component ends on a
    placeholder whose value shape is known, e.g. `{date}`.
    """
    head, _, tail = prefix.rpartition(sep)
    dirs = _resolve_dirs(head, prefix.startswith(sep), listdir, sep)
    if not dirs:
        return tail, [], False

    entries: list[tuple[str, bool]] = []
    seen: set[tuple[str, bool]] = set()
    for d in dirs:
        for name, is_dir in listdir(d):
            if name.startswith(".") and not tail.startswith("."):
                continue
            if (name, is_dir) in seen:
                continue
            seen.add((name, is_dir))
            entries.append((name, is_dir))
    entries.sort()

    regex, shaped = _tail_regex(tail, placeholder_shapes())
    matched = _apply(regex, entries)
    if not matched:
        # A shape is a guess about how values look; retry without it.
        regex, shaped = _tail_regex(tail, None)
        matched = _apply(regex, entries)
    return tail, matched, shaped


def _apply(regex: re.Pattern, entries) -> list[tuple[str, bool, str]]:
    matched = []
    for name, is_dir in entries:
        m = regex.match(name)
        if m:
            matched.append((name, is_dir, name[m.end():]))
    return matched


def complete_path(prefix: str, listdir, sep: str = "/") -> Completion:
    """Complete the last component of *prefix*, treating placeholders as `*`.

    Only the text *after* the last placeholder is completed, so placeholders
    already typed survive: `plots/{sensor}/2024-0` + Tab lists what every
    sensor directory has under it and extends the `2024-0` part only.
    """
    tail, matched, shaped = _match_entries(prefix, listdir, sep)
    if not matched:
        return Completion()

    closed_level = False
    if tail.endswith("}"):
        # The component ends on a placeholder: there is no partial word to
        # extend, so complete with what all candidates have in common instead.
        append = _append_after_placeholder(matched, sep, shaped)
        # A placeholder stands for every name it matched, so once the
        # separator closes the component those names are not a choice the
        # user still has -- listing them offers a decision already made.
        # The next Tab descends and lists the level below instead.
        closed_level = append == sep
    elif len(matched) == 1:
        name, is_dir, rest = matched[0]
        append = rest + (sep if is_dir else "")
    else:
        append = os.path.commonprefix([rest for _, _, rest in matched])

    if len(matched) == 1 or closed_level:
        return Completion(append)
    shown = [name + (sep if is_dir else "") for name, is_dir, _ in matched]
    if len(shown) > _MAX_MATCHES:
        extra = len(shown) - _MAX_MATCHES
        shown = shown[:_MAX_MATCHES] + [f"(+{extra} more)"]
    return Completion(append, shown)


def completion_words(prefix: str, listdir, sep: str = "/") -> list[str]:
    """Like `complete_path`, but as whole words — what a shell expects.

    Each candidate is the typed *prefix* with one match appended, so the
    placeholders in it survive the completion.
    """
    tail, matched, shaped = _match_entries(prefix, listdir, sep)
    if not matched:
        return []
    if tail.endswith("}"):
        # No partial word to extend — offer the one shared completion, if any.
        append = _append_after_placeholder(matched, sep, shaped)
        return [prefix + append] if append else []
    # A placeholder swallows what differs, so several files can share a word.
    words = [prefix + rest + (sep if is_dir else "") for _, is_dir, rest in matched]
    return list(dict.fromkeys(words))


def _append_after_placeholder(matched, sep: str, shaped: bool = False) -> str:
    if shaped:
        return _append_after_shaped_placeholder(matched, sep)
    names = [name for name, _, _ in matched]
    if len(names) > 1:
        suffix = _delimited_suffix(_common_suffix(names))
        # Every name must be strictly longer, or the placeholder would have to
        # match the empty string for one of them.
        if suffix and all(len(n) > len(suffix) for n in names):
            return suffix
    if all(is_dir for _, is_dir, _ in matched):
        return sep
    return ""


def _append_after_shaped_placeholder(matched, sep: str) -> str:
    """Complete a known placeholder only up to the next token boundary.

    `{date}` stands for one field, so over 2024-03-15_L2.png and
    2024-03-16_L3.png it completes to `{date}_`, not `{date}_L`, leaving room
    for the placeholder that comes next.
    """
    rests = [rest for _, _, rest in matched]
    all_dirs = all(is_dir for _, is_dir, _ in matched)
    if len(set(rests)) == 1:
        # Nothing to choose between: everything after the value is shared.
        return rests[0] + (sep if all_dirs else "")

    # The candidates diverge, so stop at the last boundary before they do.
    common = os.path.commonprefix(rests)
    boundary = ""
    for i, ch in enumerate(common):
        if ch in _DELIMS or ch == sep:
            boundary = common[:i + 1]
    if not boundary and all_dirs:
        return sep
    return boundary


def _common_suffix(names) -> str:
    rev = os.path.commonprefix([n[::-1] for n in names])
    return rev[::-1]


def _delimited_suffix(suffix: str) -> str:
    """Trim *suffix* to start at a delimiter, so it cuts on a token boundary."""
    for i, ch in enumerate(suffix):
        if ch in _DELIMS:
            return suffix[i:]
    return ""


def _tail_regex(tail: str, shapes: dict[str, str] | None) -> tuple[re.Pattern, bool]:
    """Match a filename against the typed component.

    Placeholders match anything, unless *shapes* is given and names the
    placeholder, in which case it matches only that value shape.  The second
    return value says whether the component ends on such a shaped placeholder.
    """
    segments = _PLACEHOLDER_SPLIT_RE.split(tail)
    parts: list[str] = []
    shaped = False
    for i, segment in enumerate(segments):
        if i % 2 == 0:
            parts.append(_literal_regex(segment))
            continue
        shape = shape_for(segment, shapes) if shapes is not None else None
        parts.append(f"(?:{shape})" if shape else ".*?")
        shaped = bool(shape) and i == len(segments) - 2
    return re.compile("".join(parts)), shaped


def _literal_regex(literal: str) -> str:
    return re.escape(literal).replace(r"\*", ".*").replace(r"\?", ".")


def _resolve_dirs(head: str, absolute: bool, listdir, sep: str) -> list[str]:
    """Expand the directory part of a prefix into the real directories it names."""
    current = [sep if absolute else ""]
    for part in head.split(sep):
        if not part:
            continue
        if _is_wild(part):
            pattern = PLACEHOLDER_RE.sub("*", part)
            nxt = [
                _join(d, name, sep)
                for d in current
                for name, is_dir in listdir(d)
                if is_dir and fnmatch.fnmatchcase(name, pattern)
            ]
        else:
            nxt = [_join(d, part, sep) for d in current]
        current = nxt[:_MAX_DIRS]
        if not current:
            return []
    return current


def _is_wild(part: str) -> bool:
    return has_placeholder(part) or "*" in part or "?" in part


def _join(directory: str, name: str, sep: str) -> str:
    if not directory:
        return name
    if directory.endswith(sep):
        return directory + name
    return directory + sep + name


# ── directory listers ────────────────────────────────────────────────────────

def local_listdir():
    """Return a caching `listdir` over the local filesystem."""
    cache: dict[str, list[tuple[str, bool]]] = {}

    def _listdir(path: str) -> list[tuple[str, bool]]:
        if path in cache:
            return cache[path]
        target = os.path.expanduser(path) if path else "."
        if re.fullmatch(r"[A-Za-z]:", target):  # bare Windows drive → its root
            target += "/"
        try:
            with os.scandir(target) as it:
                entries = [(e.name, e.is_dir()) for e in it]
        except OSError:
            entries = []
        cache[path] = entries
        return entries

    return _listdir


def sftp_isdir(sftp, path: str, st_mode: int | None) -> bool:
    """Whether the remote *path* is a directory, looking through symlinks.

    `listdir_attr` reports lstat-style modes, so a symlinked directory never
    sets S_ISDIR and a plain mode check would take it for a file (and, when
    walking, stop at it).  Stat through the link instead to see what it is.
    """
    if st_mode is None:
        return False
    if _stat.S_ISDIR(st_mode):
        return True
    if not _stat.S_ISLNK(st_mode):
        return False
    try:
        target = sftp.stat(path)
    except Exception:
        return False
    return target.st_mode is not None and _stat.S_ISDIR(target.st_mode)


def sftp_listdir(sftp):
    """Return a caching `listdir` over an open paramiko SFTP session."""
    cache: dict[str, list[tuple[str, bool]]] = {}

    def _listdir(path: str) -> list[tuple[str, bool]]:
        if path in cache:
            return cache[path]
        base = path.rstrip("/") if path else "."
        try:
            entries = [
                (e.filename, sftp_isdir(sftp, f"{base}/{e.filename}", e.st_mode))
                for e in sftp.listdir_attr(path or ".")
            ]
        except Exception:
            entries = []
        cache[path] = entries
        return entries

    return _listdir


# ── shell completion ─────────────────────────────────────────────────────────
#
# `juxt-complete` backs the bash function in juxt/completion.bash.  It must stay
# import-light — no Qt — so pressing Tab at a shell prompt costs milliseconds.

# `--pin NAME VALUE ...` pins a placeholder whatever its name, also one that
# is a juxt option itself (`{name}`, `{grid}`, ...), where `--NAME` would be
# that option.  Read by `_parse_axis_pins` in juxt/__main__.py, not argparse.
PIN_OPTION = "--pin"

# The options by what they are for, in the order they are offered (the groups
# of `juxt --help`).  A short form sits next to its long one.  Together they
# mirror the parser in juxt/__main__.py, plus PIN_OPTION; a test keeps them in sync.
CLI_OPTION_GROUPS: dict[str, list[str]] = {
    "pins": [PIN_OPTION],
    "detection": ["-s", "--separator", "-a", "--auto", "--max-depth", "--template-axis",
                  "--full-path", "--squeeze", "--subset-interactive"],
    "remote": ["--cached", "--cache-dir", "--watch-interval", "--no-watch"],
    "panels": ["--info", "--no-info", "--status-bar", "--no-status-bar", "--keys", "--no-keys"],
    "grid": ["--grid", "--grid-layout", "--grid-values", "--no-sharex", "--no-sharey"],
    "start view": ["--axis-h", "--axis-v", "--name"],
    "output": ["--list-axes", "--save", "-h", "--help", "-V", "--version"],
}
CLI_OPTIONS = [opt for group in CLI_OPTION_GROUPS.values() for opt in group]


def _alphabetical_key(option: str) -> tuple[str, str]:
    """Sort key like a locale-aware `sort`: dashes and case do not count."""
    return re.sub(r"[^a-z0-9]", "", option.lower()), option


def option_candidates(cur: str, pins: list[str]) -> list[str]:
    """What `--<Tab>` offers for the word *cur*, given the template's *pins*.

    "grouped" (the default): the pins, then the options by group, see
    `offered_options`.  "alphabetical": every pin and option that starts with
    *cur*, in one alphabetical list.
    """
    if completion_order() == "alphabetical":
        return sorted((o for o in pins + CLI_OPTIONS if o.startswith(cur)), key=_alphabetical_key)
    if cur == "-":
        return offered_options(cur)
    # Pins first: with a template on the line they are what is wanted most.
    return [o for o in pins if o.startswith(cur)] + offered_options(cur)


def offered_options(cur: str) -> list[str]:
    """The options worth listing for the word *cur*, in group order.

    A bare `-` offers the short ones only.  The `--no-X` negations stay out of
    a plain `--` listing, where they would double it, and appear once `--n` is
    typed.  Whatever *cur* spells out in full is always offered.
    """
    if cur == "-":
        return [o for o in CLI_OPTIONS if not o.startswith("--")]
    return [o for o in CLI_OPTIONS
            if o.startswith(cur) and (cur.startswith("--n") or not o.startswith("--no-"))]


# Options taking a value juxt cannot know before the images are scanned.
_OPAQUE_VALUE_OPTIONS = {
    "-s", "--separator",
    "--template-axis",
    "--axis-h", "--axis-v",
    "--grid", "--grid-layout", "--grid-values",
    "--max-depth",
    "--name",
    "--watch-interval",
}

# Options whose value is a path, completed like PATH itself.
_PATH_OPTIONS = {"--save"}


# Options whose value is the name of one of the template's {placeholders}.
_AXIS_NAME_OPTIONS = {"--axis-h", "--axis-v", "--grid"}

# Every option that takes a value, i.e. whose argument is not PATH.
_VALUE_OPTIONS = _OPAQUE_VALUE_OPTIONS | _PATH_OPTIONS

# Options argparse gives `nargs="+"`: they swallow every word up to the next flag.
_GREEDY_OPTIONS = {"-s", "--separator", "--grid-values"}

# Discovery is a filesystem scan, so it gets a time budget: past it, completion
# gives up on values rather than freezing the prompt (a cold network share, or
# a `{**name}` walk over a large tree).  JUXT_COMPLETE_TIMEOUT overrides it.
DISCOVERY_TIMEOUT = 0.5


def _unquote(word: str) -> str:
    """Strip one pair of enclosing quotes (or a lone opening one) from *word*.

    The shell hands completion the words as typed, so a template written
    `"plots/{sensor}.png"` arrives with its quotes.  Only a leading quote is
    acted on, so a Windows path with backslashes passes through untouched.
    """
    if word[:1] in ("'", '"'):
        return word[1:-1] if len(word) > 1 and word[-1] == word[0] else word[1:]
    return word


def placeholder_names(template: str) -> list[str]:
    """The axis names a template defines, in order of appearance, without repeats.

    Anonymous `{}` get their generated `axis_N` names and the `**` marker of a
    recursive `{**name}` is dropped, so these are the names `--NAME` pins use.
    """
    names = PLACEHOLDER_NAME_RE.findall(normalize_template(template))
    return list(dict.fromkeys(n[2:] if n.startswith("**") else n for n in names))


def _is_flag(word: str) -> bool:
    """True for an option word; a lone `-` is a value, as it is for argparse."""
    return word.startswith("-") and len(word) > 1


def _split_command_line(words: list[str]) -> tuple[str | None, list[str]]:
    """Find PATH among *words*: `(template, words_after_it)`.

    PATH is the first word that is neither an option nor an option's value.
    Pins must come after it, so everything of interest is in the second part.
    """
    i = 0
    while i < len(words):
        word = words[i]
        if not word:
            i += 1
            continue
        if _is_flag(word):
            i += 1
            if "=" in word:
                continue
            if word in _GREEDY_OPTIONS:
                while i < len(words) and not _is_flag(words[i]):
                    i += 1
            elif word in _VALUE_OPTIONS:
                i += 1
            continue
        return word, words[i + 1:]
    return None, []


def _flag_groups(words: list[str]) -> list[tuple[str, list[str]]]:
    """Group *words* into `(flag, [values...])`, in order; leading values are dropped."""
    groups: list[tuple[str, list[str]]] = []
    for word in words:
        if _is_flag(word):
            groups.append((word, []))
        elif groups:
            groups[-1][1].append(word)
    return groups


def is_reserved_axis_name(name: str) -> bool:
    """True when `--NAME` is a juxt option, so the placeholder *name* can only
    be pinned as `--pin NAME VALUE ...`."""
    return f"--{name}" in CLI_OPTIONS


def pin_flag(name: str) -> list[str]:
    """The words that start a pin of the placeholder *name* on the command
    line: `--NAME`, or `--pin NAME` for a reserved name."""
    return [PIN_OPTION, name] if is_reserved_axis_name(name) else [f"--{name}"]


def _is_pin_flag(flag: str, names: list[str]) -> bool:
    """True when *flag* is `--NAME` for a placeholder NAME and not a juxt option."""
    return flag.startswith("--") and flag not in CLI_OPTIONS and flag[2:] in names


def _pin_group(flag: str, vals: list[str], names: list[str]) -> tuple[str, list[str]] | None:
    """`(NAME, values)` of a flag group that pins a placeholder, in either
    form (`--NAME ...` or `--pin NAME ...`); None for any other group."""
    if flag == PIN_OPTION:
        return (vals[0], vals[1:]) if vals and vals[0] in names else None
    return (flag[2:], vals) if _is_pin_flag(flag, names) else None


def _pins_from(groups, names: list[str], skip: str | None = None) -> dict[str, list[str]]:
    """The pins typed so far, minus the placeholder *skip*."""
    pins = {}
    for flag, vals in groups:
        pin = _pin_group(flag, vals, names)
        if pin and pin[1] and pin[0] != skip:
            pins[pin[0]] = pin[1]
    return pins


@contextlib.contextmanager
def _time_budget(seconds: float):
    """Raise TimeoutError in the body after *seconds* (POSIX main thread only).

    Elsewhere there is no way to interrupt a scan, so the body just runs.
    """
    if (seconds <= 0 or not hasattr(signal, "setitimer")
            or threading.current_thread() is not threading.main_thread()):
        yield
        return

    def _expired(*_):
        raise TimeoutError("completion time budget exceeded")

    previous = signal.signal(signal.SIGALRM, _expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def discover_values(template: str, name: str, pins: dict[str, list[str]],
                    timeout: float | None = None) -> list[str]:
    """The values the placeholder *name* takes on disk, given the *pins* typed so far.

    This is the same scan juxt runs at startup, so what completion offers is
    what the viewer would find: pins narrow it exactly as they do there, which
    is what keeps `--sensor SMOS --model <Tab>` cheap and relevant.  *pins* are
    as typed, so a pattern pin (`--sensor 'A*'`) narrows the same way.  Returns
    an empty list for anything that cannot be scanned locally (a remote, a plain
    directory, a YAML config) and for a scan that fails or runs out of time.
    """
    from pathlib import Path

    from .detect import (_axes_from_local_template, _is_remote_pattern,
                         has_bare_wildcard, parse_pins, resolve_wildcard_template)

    raw = expand_home(normalize_template(template))
    wildcard = has_bare_wildcard(raw)
    if (_is_remote_pattern(raw) or raw.lower().endswith((".yaml", ".yml"))
            or Path(raw).is_dir() or not ("{" in raw or wildcard)):
        return []
    if timeout is None:
        try:
            timeout = float(os.environ.get("JUXT_COMPLETE_TIMEOUT", ""))
        except ValueError:
            timeout = DISCOVERY_TIMEOUT
    try:
        pins = parse_pins(pins)
        with _time_budget(timeout):
            if wildcard:
                _, axes = resolve_wildcard_template(raw, pinned=pins)
            else:
                _, axes = _axes_from_local_template(raw, pinned=pins)
    except (ValueError, OSError):  # TimeoutError is an OSError
        return []
    return list(axes.get(name, []))


def _option_value(words: list[str], flag: str) -> str | None:
    """The word right after the last *flag* in *words*, if any."""
    for i in range(len(words) - 2, -1, -1):
        if words[i] == flag:
            return words[i + 1]
    return None


def _flag_value_candidates(flag: str, vals: list[str], template: str | None,
                           names: list[str], groups, words: list[str],
                           word: str, cur_quoted: bool = False) -> list[str] | None:
    """Candidates for the value of *flag*, *vals* being what it already has.

    None means juxt has no opinion (not an option with knowable values, or a
    scan that found nothing), so the caller falls back to completing a path:
    a pinned value may be a directory that no `*` would discover.  An empty
    list means there is simply nothing left to offer, e.g. every value is
    already on the line.
    """
    if template is None:
        return None
    if flag in _AXIS_NAME_OPTIONS:
        return None if vals else [n for n in names if n.startswith(word)]

    if flag == PIN_OPTION and not vals:
        return [n for n in names if n.startswith(word)]

    from .detect import is_pin_pattern, parse_pin

    pin_group = _pin_group(flag, vals, names)
    pin = pin_group is not None
    if flag == "--grid-values":
        axis = _option_value(words, "--grid")
        if axis not in names:
            return None
        pool = discover_values(template, axis, _pins_from(groups, names))
    elif pin:
        axis, vals = pin_group
        pool = discover_values(template, axis, _pins_from(groups, names, skip=axis))
    else:
        return None
    if pin and is_pin_pattern(word):
        return _pattern_word(word, cur_quoted, pool)
    if not pool:
        return None
    patterns = []
    if pin:
        for v in vals:
            try:
                spec = parse_pin(v)
            except ValueError:
                continue
            if not isinstance(spec, str):
                patterns.append(spec)
    found = [shlex.quote(v) for v in pool
             if v not in vals and v.startswith(word)
             and not any(p.matches(v) for p in patterns)]
    # A typed prefix that matches no value is probably a path; nothing typed
    # and nothing left means every value is already on the line.
    return found if found or not word else None


def _pattern_word(word: str, quoted: bool, pool: list[str]) -> list[str]:
    """The candidates for a pin *word* that is a pattern, given the *pool* of
    values on disk.

    The pattern is kept as typed: bash would replace it with the longest
    prefix its matches share (`A*` with A1 and A2 becomes `A`), so the values
    themselves cannot be offered.  Tab instead closes the word when it matches
    something, and does nothing (no candidate) when it does not, which flags a
    typo before juxt is even started.  An invalid regex matches nothing.
    """
    from .detect import parse_pin
    try:
        spec = parse_pin(word)
    except ValueError:
        return []
    if not any(spec.matches(v) for v in pool):
        return []
    # Inside an open quote readline closes the quote itself; outside one the
    # pattern has to be quoted, or the shell would glob it.
    return [word if quoted else shlex.quote(word)]


def cli_complete(cur: str, prev: str = "", words: list[str] | None = None) -> list[str]:
    """Candidates for the word *cur*.

    *words* is every word on the line before *cur*, command name excluded.  It
    lets completion see the template and the `--NAME` pins typed so far; without
    it only *prev* is known and the option values below cannot be completed.
    """
    if words is None:
        words = [prev] if prev else []
    if prev in (":", "="):
        # COMP_WORDBREAKS split a host:path or --option=value in two.
        return []

    words = [_unquote(w) for w in words]
    word = _unquote(cur)
    template, tail = _split_command_line(words)
    names = placeholder_names(template) if template else []
    groups = _flag_groups(tail)

    if cur.startswith("-"):
        if prev in _OPAQUE_VALUE_OPTIONS:
            return []
        if prev not in _PATH_OPTIONS:
            # The template's placeholders are offered as --NAME pins too
            # (a reserved name only through --pin, which is in CLI_OPTIONS).
            used = {f"--{pin[0]}" for flag, vals in groups
                    if (pin := _pin_group(flag, vals, names))}
            pins = [f"--{n}" for n in names
                    if not is_reserved_axis_name(n) and f"--{n}" not in used]
            return option_candidates(cur, pins)

    # An option placed before PATH is not in `groups`, but may be the previous word.
    if prev in _OPAQUE_VALUE_OPTIONS and not (groups and groups[-1][0] == prev):
        groups = groups + [(prev, [])]
    if groups:
        flag, vals = groups[-1]
        found = _flag_value_candidates(flag, vals, template, names, groups, words, word,
                                       cur_quoted=cur[:1] in ("'", '"'))
        if found is not None:
            return found
        if flag in _OPAQUE_VALUE_OPTIONS and not vals:
            return []  # the value is free text juxt cannot know

    from .detect import _is_remote_pattern
    if _is_remote_pattern(word):
        return []  # listing a remote needs a live SFTP session — app only
    # Inside an open quote the shell replaces only the text after the quote,
    # so the candidates are built from (and returned without) it.
    return completion_words(word, local_listdir())


def bash_script() -> str:
    """The bash completion function, for `eval "$(juxt-complete --bash)"`."""
    from pathlib import Path
    return (Path(__file__).parent / "completion.bash").read_text(encoding="utf-8")


# Flags understood both by `juxt-complete` and by `juxt` itself, so the shell
# has something to call whichever of the two is installed.
SCRIPT_FLAGS = ("--bash", "--zsh", "--bash-completion")
WORDS_FLAG = "--complete-words"


def main(argv: list[str] | None = None) -> int:
    """Entry point of the `juxt-complete` helper command."""
    import sys
    # A text-mode stdout on Windows rewrites every newline as CRLF.  The shell
    # reads this output a line at a time, so the CR survives into the candidate
    # and lands on the command line.  Keep the stream byte-exact.
    try:
        sys.stdout.reconfigure(newline="\n")
    except (AttributeError, ValueError):
        pass  # stdout replaced by a plain object (pytest's capsys, a pipe wrapper)
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "--":
        args = args[1:]
    if args and args[0] in SCRIPT_FLAGS:
        sys.stdout.write(bash_script())
        return 0
    if args and args[0] == WORDS_FLAG:
        args = args[1:]
    cur = args[-1] if args else ""
    prev = args[-2] if len(args) > 1 else ""
    for word in cli_complete(cur, prev, args[:-1]):
        print(word)
    return 0


if __name__ == "__main__":  # python -m juxt.complete, when the script is absent
    raise SystemExit(main())
