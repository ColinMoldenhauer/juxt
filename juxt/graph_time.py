"""Dates and times on a graph axis.

A time axis holds seconds since 1970-01-01 00:00 UTC, so the axis arithmetic of
`graphs.GraphAxis` stays plain linear.  This module reads the labels printed on
such an axis and writes values back as text.  It uses only the standard library.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_MONTHS = {m: i for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_MONTH = r"(?P<mon>[A-Za-z]{3,9})\.?"
YEAR_MIN, YEAR_MAX = 1800, 2200           # four digits in this range read as a year

_TIME = r"(?:[T ](?P<H>\d{1,2}):(?P<M>\d{2})(?::(?P<S>\d{2}))?)?"
_PATTERNS = (
    # (regex, fields): year first
    (re.compile(r"(?P<y>\d{4})[-/](?P<m>\d{1,2})[-/](?P<d>\d{1,2})" + _TIME), "ymd"),
    (re.compile(r"(?P<y>\d{4})[-/](?P<m>\d{1,2})"), "ym"),
    (re.compile(r"(?P<y>\d{4})"), "y"),
    # day first with dots, or either order with slashes / dashes
    (re.compile(r"(?P<a>\d{1,2})\.(?P<b>\d{1,2})\.(?P<y>\d{4})" + _TIME), "dmy"),
    (re.compile(r"(?P<a>\d{1,2})[/-](?P<b>\d{1,2})[/-](?P<y>\d{4})" + _TIME), "ab-y"),
    # month names
    (re.compile(_MONTH + r"[ -]?'?(?P<y>\d{4})"), "mon-y"),
    (re.compile(r"(?P<d>\d{1,2})[ -]" + _MONTH + r"[ -](?P<y>\d{4})" + _TIME), "d-mon-y"),
)


def to_seconds(dt: datetime) -> float:
    """Seconds since the epoch of *dt* (naive values are taken as UTC)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (dt - _EPOCH).total_seconds()


def from_seconds(s: float) -> datetime:
    """The UTC date and time *s* seconds after the epoch."""
    return _EPOCH + timedelta(seconds=s)


def _make(y, m, d, g) -> float | None:
    try:
        dt = datetime(int(y), int(m), int(d), int(g.get("H") or 0), int(g.get("M") or 0), int(g.get("S") or 0))
    except (ValueError, TypeError):
        return None
    return to_seconds(dt)


def parse_datetime(text: str) -> list[float]:
    """The moments (seconds since the epoch) a date label may mean; [] if it is none.

    A label that can be read two ways (`03/04/2020`: day first or month first)
    gives both, day first as the first.  A bare year is the start of that year,
    `2020-03` the start of March: ticks sit at such moments.
    """
    t = text.strip()
    for rx, kind in _PATTERNS:
        m = rx.fullmatch(t)
        if m is None:
            continue
        g = m.groupdict()
        if kind in ("ymd", "ym", "y"):
            y = int(g["y"])
            if not YEAR_MIN <= y <= YEAR_MAX:
                return []
            s = _make(y, g.get("m") or 1, g.get("d") or 1, g)
            return [s] if s is not None else []
        if kind == "dmy":
            s = _make(g["y"], g["b"], g["a"], g)
            return [s] if s is not None else []
        if kind == "ab-y":
            out = [s for s in (_make(g["y"], g["b"], g["a"], g), _make(g["y"], g["a"], g["b"], g)) if s is not None]
            return list(dict.fromkeys(out))
        mon = _MONTHS.get(g["mon"][:3].lower())
        if mon is None or not g["mon"].lower().startswith(g["mon"][:3].lower()):
            return []
        s = _make(g["y"], mon, g.get("d") or 1, g)
        return [s] if s is not None else []
    return []


def is_year(text: str) -> bool:
    """Is *text* just a four-digit year?"""
    t = text.strip()
    return bool(re.fullmatch(r"\d{4}", t)) and YEAR_MIN <= int(t) <= YEAR_MAX


def is_date_token(text: str) -> bool:
    """Is *text* a date written with separators or a month name (`2020-03-01`, `Jan 2020`)?"""
    return bool(re.search(r"[-/:.A-Za-z]", text)) and bool(parse_datetime(text))


def fmt_time(s: float, span: float) -> str:
    """A moment for a readout; more digits the shorter the axis *span* (in seconds)."""
    try:
        dt = from_seconds(s)
    except (OverflowError, ValueError):
        return f"{s:.6g}"
    span = abs(span)
    if span >= 5 * 86400:
        return dt.strftime("%Y-%m-%d")
    if span >= 5 * 3600:
        return dt.strftime("%Y-%m-%d %H:%M")
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def iso(s: float) -> str:
    """A moment as text that `parse_datetime` reads back (date only at midnight)."""
    try:
        dt = from_seconds(s)
    except (OverflowError, ValueError):
        return f"{s:.6g}"
    if dt.hour == dt.minute == dt.second == 0 and dt.microsecond == 0:
        return dt.strftime("%Y-%m-%d")
    return dt.strftime("%Y-%m-%dT%H:%M:%S")
