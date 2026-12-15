"""Read the data range of a graph from the numbers and dates printed at its ticks.

The labels beside the left and bottom edge of a plot area are read with
`tesseract` (an optional external program, looked up on PATH).  Each label
gives one (pixel, value) pair; a robust fit tells a linear axis from a log axis
or a time axis, and drops misread labels.  Labels that are rotated are read from
a strip turned upright.  Nothing here depends on Qt: the viewer hands in a
function that cuts a strip out of the image, turned by an angle, as PNG bytes.
"""
from __future__ import annotations

import math
import os
import re
import shutil
import string
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from . import graph_time

PAD = 12                      # white margin around a strip, in enlarged pixels (tesseract likes room)
MIN_CONF = 40                 # words below this tesseract confidence are ignored
NUMBER_CHARS = "0123456789.-+eE"
DATE_CHARS = "0123456789-/.: " + string.ascii_letters
TIMEOUT = 30                  # seconds per tesseract run
INK = 48                      # grey levels off the background that count as ink
MAX_TICK = 25                 # longest tick mark that is cut off, in pixels
X_ANGLES = (0, 90, -90, 45, -45)   # strip turns tried for the x labels, clockwise, in degrees
Y_ANGLES = (0, 90, -90)

_MINUS = str.maketrans({"−": "-", "‒": "-", "–": "-", "—": "-"})
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")


class OcrError(RuntimeError):
    """tesseract ran but failed, or could not be run."""


def find_tesseract() -> str | None:
    """Path of the `tesseract` program on the current PATH, or None."""
    return shutil.which("tesseract")


@dataclass
class Word:
    """A recognised word; position and size in pixels of the PNG that was read."""

    text: str
    conf: float
    px: float
    py: float
    w: float = 0.0
    h: float = 0.0


def rotated_size(w: int, h: int, angle: float) -> tuple[int, int]:
    """Size of the canvas that holds a *w* x *h* image turned by *angle* degrees."""
    if angle % 360 == 0:
        return w, h
    a = math.radians(angle)
    c, s = abs(math.cos(a)), abs(math.sin(a))
    return math.ceil(round(w * c + h * s, 3)), math.ceil(round(w * s + h * c, 3))


@dataclass
class Frame:
    """Where a strip came from: maps pixels of its (enlarged, padded, turned) PNG to the image."""

    x0: float
    y0: float
    sw: int             # strip size in image pixels
    sh: int
    scale: int
    angle: float = 0.0  # clockwise, about the centre

    def padded(self) -> tuple[int, int]:
        return self.sw * self.scale + 2 * PAD, self.sh * self.scale + 2 * PAD

    def png_size(self) -> tuple[int, int]:
        return rotated_size(*self.padded(), self.angle)

    def to_image(self, px: float, py: float) -> tuple[float, float]:
        w, h = self.padded()
        w2, h2 = self.png_size()
        a = math.radians(self.angle)
        dx, dy = px - w2 / 2, py - h2 / 2
        xs = dx * math.cos(a) + dy * math.sin(a)
        ys = -dx * math.sin(a) + dy * math.cos(a)
        return (self.x0 + (xs + w / 2 - PAD) / self.scale, self.y0 + (ys + h / 2 - PAD) / self.scale)


def parse_number(text: str) -> float | None:
    """The number written in *text*, or None if it is not one."""
    t = text.strip().translate(_MINUS).rstrip("-+.")      # a tick mark beside the label reads as a trailing "-"
    if not _NUMBER.fullmatch(t):
        return None
    try:
        v = float(t)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def parse_tsv(tsv: str) -> list[Word]:
    """Words of tesseract's TSV output, positioned in the PNG that was read."""
    words = []
    for line in tsv.splitlines()[1:]:
        c = line.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        try:
            left, top, w, h, conf = int(c[6]), int(c[7]), int(c[8]), int(c[9]), float(c[10])
        except ValueError:
            continue
        words.append(Word(c[11].strip(), conf, left + w / 2, top + h / 2, w, h))
    return words


def ocr_words(exe: str, png: bytes, psm: int = 6, chars: str = NUMBER_CHARS) -> list[Word]:
    """Run *exe* on the PNG *png* and return its words (see `parse_tsv`).

    *psm* is tesseract's page segmentation mode: 6 reads a block of lines, 11
    sparse text.  Only the characters *chars* are recognised.
    """
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    with tempfile.TemporaryDirectory(prefix="juxt-ocr-") as d:
        path = Path(d) / "strip.png"
        path.write_bytes(png)
        cmd = [exe, str(path), "stdout", "--psm", str(psm), "--dpi", "300",
               "-c", f"tessedit_char_whitelist={chars}", "tsv"]
        try:
            run = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT,
                                 creationflags=flags, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        except (OSError, subprocess.TimeoutExpired) as e:
            raise OcrError(f"could not run tesseract: {e}") from e
    if run.returncode != 0:
        raise OcrError(f"tesseract failed ({run.returncode}): {run.stderr.strip()[:200]}")
    return parse_tsv(run.stdout)


@dataclass
class AxisFit:
    """pixel -> value of one axis: linear, linear in log10(value), or time (linear, in seconds)."""

    log: bool
    slope: float        # model units per pixel
    intercept: float    # model value at pixel 0
    used: int           # labels that agree with the fit
    total: int          # labels offered
    rms: float          # pixel error of the labels that agree
    time: bool = False  # values are seconds since 1970-01-01 UTC
    years: bool = False  # a time axis whose labels are all bare years

    def value_at(self, pix: float) -> float:
        m = self.intercept + self.slope * pix
        return 10 ** m if self.log else m


def fit_axis(points: list[tuple[float, float]], min_points: int = 3, allow_log: bool = True) -> AxisFit | None:
    """Fit (pixel, value) labels with a linear and a log10 axis; keep the better.

    Every pair of labels proposes a line.  The one most labels sit on (within a
    few pixels) wins, and is then refined by least squares over those labels, so
    a misread label does not matter.  At least *min_points* and half of all
    labels must agree.  Ties go to the linear axis.  *allow_log* False tries
    the linear axis only.
    """
    best, best_key = None, None
    pts = sorted(set(points))
    if len(pts) < min_points:
        return None
    span = pts[-1][0] - pts[0][0]
    tol = 2.0 + 0.004 * span
    for log in (False, True) if allow_log else (False,):
        mp = [(p, math.log10(v) if log else v) for p, v in pts if not log or v > 0]
        if len(mp) < min_points:
            continue
        top = None
        for i in range(len(mp)):
            for j in range(i + 1, len(mp)):
                (p1, m1), (p2, m2) = mp[i], mp[j]
                if abs(p2 - p1) < 5 or m1 == m2:
                    continue
                a = (p2 - p1) / (m2 - m1)                    # pixels per model unit
                inl = [(p, m) for p, m in mp if abs(p - (p1 + a * (m - m1))) <= tol]
                if top is None or len(inl) > len(top):
                    top = inl
        if top is None or len(top) < min_points or len(top) < 0.5 * len(pts):
            continue
        n = len(top)
        mm, mpix = sum(m for _, m in top) / n, sum(p for p, _ in top) / n
        sxx = sum((m - mm) ** 2 for _, m in top)
        if sxx == 0:
            continue
        a = sum((m - mm) * (p - mpix) for p, m in top) / sxx
        if a == 0:
            continue
        b = mpix - a * mm
        rms = math.sqrt(sum((p - (a * m + b)) ** 2 for p, m in top) / n)
        fit = AxisFit(log, 1.0 / a, -b / a, n, len(pts), rms)
        key = (fit.used, -fit.rms)
        if best is None or key > best_key:
            best, best_key = fit, key
    return best


def _background(grey: bytes, w: int, box: tuple[int, int, int, int]) -> int:
    x0, y0, x1, y1 = box
    return Counter(grey[y * w + x] for y in range(y0, y1, 3) for x in range(x0, x1, 3)).most_common(1)[0][0]


def has_ink(grey: bytes, w: int, box: tuple[int, int, int, int], min_pixels: int = 8) -> bool:
    """Does *box* hold anything but its background?"""
    x0, y0, x1, y1 = box
    bg, n = _background(grey, w, box), 0
    for y in range(y0, y1):
        row = grey[y * w + x0:y * w + x1]
        n += sum(1 for v in row if abs(v - bg) > INK)
        if n >= min_pixels:
            return True
    return False


def trim_left_ticks(grey: bytes, w: int, box: tuple[int, int, int, int], rows: tuple[int, int]) -> int:
    """Right edge of the strip *box* with the tick marks beside the plot area cut off.

    A tick starts right at the axis line and ends in a blank column before the
    label.  Left in, it sticks to the digits and spoils the reading.  The box is
    unchanged (its right edge is returned) when no ink touches the axis line.
    *rows* limits the check to the rows of the plot area.
    """
    x0, _, x1, _ = box
    bg, (ra, rb) = _background(grey, w, box), rows

    def ink(x):
        return any(abs(grey[y * w + x] - bg) > INK for y in range(ra, rb))

    if x1 - x0 < 4 or not (ink(x1 - 1) or ink(x1 - 2)):
        return x1
    x = x1 - 1
    while x >= x0 and ink(x) and x1 - x <= MAX_TICK:
        x -= 1
    return x if x >= x0 and x1 - x <= MAX_TICK and x - x0 >= 4 else x1


def trim_bottom_ticks(grey: bytes, w: int, box: tuple[int, int, int, int], cols: tuple[int, int]) -> int:
    """Top edge of the strip *box* with the tick marks below the plot area cut off (see `trim_left_ticks`)."""
    _, y0, _, y1 = box
    bg, (ca, cb) = _background(grey, w, box), cols

    def ink(y):
        return any(abs(grey[y * w + x] - bg) > INK for x in range(ca, cb))

    if y1 - y0 < 4 or not (ink(y0) or ink(y0 + 1)):
        return y0
    y = y0
    while y < y1 and ink(y) and y - y0 <= MAX_TICK:
        y += 1
    return y if y < y1 and y - y0 <= MAX_TICK and y1 - y >= 4 else y0


def date_labels(words: Sequence[Word], min_conf: float = 0) -> list[tuple[Word, list[float]]]:
    """Words that read as dates, with the moments they may mean.

    Neighbours on one line are joined when together they are a date: `Jan` and
    `2020`, or a date and a time.  The joined word spans both.  tesseract's
    confidence says little for dates (correct words come with 0), so *min_conf*
    is 0 unless asked; the fit drops what does not belong.
    """
    ws = sorted((w for w in words if w.conf >= min_conf), key=lambda w: w.py)
    rows: list[list[Word]] = []
    for w in ws:
        if rows and abs(w.py - rows[-1][0].py) <= 0.6 * max(w.h, rows[-1][0].h, 1):
            rows[-1].append(w)
        else:
            rows.append([w])
    out = []
    for row in rows:
        row.sort(key=lambda w: w.px)
        i = 0
        while i < len(row):
            for n in (3, 2, 1):
                group = row[i:i + n]
                if len(group) < n:
                    continue
                if any(b.px - b.w / 2 - (a.px + a.w / 2) > 1.2 * max(a.h, b.h, 1) for a, b in zip(group, group[1:])):
                    continue
                text = " ".join(w.text for w in group)
                moments = graph_time.parse_datetime(text)
                if moments:
                    left = min(w.px - w.w / 2 for w in group)
                    right = max(w.px + w.w / 2 for w in group)
                    top = min(w.py - w.h / 2 for w in group)
                    bottom = max(w.py + w.h / 2 for w in group)
                    out.append((Word(text, min(w.conf for w in group), (left + right) / 2,
                                     (top + bottom) / 2, right - left, bottom - top), moments))
                    i += n
                    break
            else:
                i += 1
    return out


def _tick_variants(points: list[tuple[float, float]], ticks: Sequence[float] | None) -> list[list[tuple[float, float]]]:
    """The labels paired in order with the ticks, if there are enough, then at their own positions.

    A rotated label is anchored at its end, so its centre is off its tick, by
    the same amount for labels of one length: a fit of the centres can be
    perfect and still shifted.  The k-th label belongs to the k-th tick.  With
    more ticks than labels (a label was missed) the run of ticks nearest to
    where the labels were read is taken.  The first variant that fits wins.
    """
    out: list[list[tuple[float, float]]] = []
    if ticks and len(ticks) >= len(points) >= 3:
        ordered, ticks = sorted(points), sorted(ticks)

        def shift(k):
            return sum(abs(ticks[k + i] - p) for i, (p, _) in enumerate(ordered))

        k = min(range(len(ticks) - len(ordered) + 1), key=shift)
        out.append([(ticks[k + i], v) for i, (_, v) in enumerate(ordered)])
    return out + [points]


def _fits(words: list[Word], frame: Frame, along: int, ticks: Sequence[float] | None, kind: str,
          rotated: bool) -> tuple[list[AxisFit], int]:
    """Every fit the words allow, and how many labels were read."""
    fits, count = [], 0
    ok = [w for w in words if w.conf >= (0 if rotated else MIN_CONF)]     # turned digits come with low confidence

    def at(w):
        return frame.to_image(w.px, w.py)[along]

    if kind != "time":
        pts = [(at(w), v) for w in ok if (v := parse_number(w.text)) is not None]
        count = max(count, len(pts))
        for variant in _tick_variants(pts, ticks if rotated else None):
            fit = fit_axis(variant)
            if fit:
                fits.append(fit)
                break
    if kind != "numeric":
        labels = date_labels(words)
        count = max(count, len(labels))
        for k in (0, 1):                                       # day first, then month first
            if k and all(len(m) == 1 for _, m in labels):
                break
            pts = [(at(w), m[min(k, len(m) - 1)]) for w, m in labels]
            for variant in _tick_variants(pts, ticks if rotated else None):
                fit = fit_axis(variant, allow_log=False)
                if fit:
                    fit.time = True
                    fit.years = all(graph_time.is_year(w.text) for w, _ in labels)
                    fits.append(fit)
                    break
    return fits, count


def _choose(fits: list[AxisFit], kind: str, along: int) -> AxisFit | None:
    """The best fit.  Bare years along x are a time axis, unless numbers were asked for."""
    if not fits:
        return None
    if kind == "auto" and along == 0:
        years = [f for f in fits if f.time and f.years]
        numeric = [f.used for f in fits if not f.time]
        if years:
            top = max(years, key=lambda f: (f.used, -f.rms))
            if top.used >= max(numeric, default=0):
                return top
    return max(fits, key=lambda f: (f.used, -f.rms))


@dataclass
class Reading:
    """What the labels of one plot area say; an axis is None where nothing fit."""

    x: AxisFit | None
    y: AxisFit | None
    x_labels: int       # labels found along the bottom edge
    y_labels: int       # labels found along the left edge


def read_axes(exe: str, rect: tuple[float, float, float, float], size: tuple[int, int], grey: bytes,
              strip: Callable[[tuple[int, int, int, int], int, float], bytes],
              ticks: tuple[Sequence[float], Sequence[float]] | None = None, kind: str = "auto") -> Reading:
    """Read the tick labels around the plot area *rect* = (left, top, right, bottom).

    *grey* is the image as packed 8-bit grey of *size* = (width, height), used to
    find the tick marks.  *strip(box, scale, angle)* returns the part *box* = (x0,
    y0, x1, y1) of the image enlarged by *scale*, padded with `PAD` white pixels
    and turned clockwise by *angle* degrees, as PNG bytes.  *ticks* are the
    positions of the tick marks along the left edge (rows) and the bottom edge
    (columns), in the same coordinates as *rect*; they pair rotated labels with
    their ticks.  *kind* is "auto", "numeric" (no dates) or "time" (dates only).
    """
    l, t, r, b = rect
    width, height = size
    scale = 3

    # Labels left of the plot area give the y axis, those below it the x axis.
    y0, y1 = max(0, int(t) - 10), min(height, int(b) + 10)
    x1 = int(l) - 2
    left_box = (max(0, x1 - 400), y0, x1, y1)
    if left_box[2] - left_box[0] >= 8 and left_box[3] - left_box[1] >= 8:
        left_box = (*left_box[:2], trim_left_ticks(grey, width, left_box, (max(0, int(t)), min(height, int(b)))), left_box[3])
    margin = 90                                         # the labels at the ends stick out of the plot area
    bx0, bx1 = max(0, int(l) - margin), min(width, int(r) + margin)
    by0 = int(b) + 2

    def bottom(tall: bool):
        box = (bx0, by0, bx1, min(height, by0 + (max(80, int(0.2 * height)) if tall else max(40, int(0.1 * height)))))
        if box[2] - box[0] >= 8 and box[3] - box[1] >= 8:
            box = (bx0, trim_bottom_ticks(grey, width, box, (int(l) + 2, int(r) - 1)), bx1, box[3])
        return box

    results, counts = [], []
    for along, angles, box_for, tick_pos in ((0, X_ANGLES, bottom, ticks[1] if ticks else None),
                                             (1, Y_ANGLES, lambda tall: left_box, ticks[0] if ticks else None)):
        found, n_labels = None, 0
        for angle in angles:
            box = box_for(angle != 0)
            if box[2] - box[0] < 8 or box[3] - box[1] < 8 or not has_ink(grey, width, box):
                break
            png = strip(box, scale, angle)
            frame = Frame(box[0], box[1], box[2] - box[0], box[3] - box[1], scale, angle)
            passes = [(6, NUMBER_CHARS), (11, NUMBER_CHARS)] if angle == 0 else [(6, NUMBER_CHARS)]
            if kind != "numeric":
                passes.append((6, DATE_CHARS))
            for psm, chars in passes:
                words = ocr_words(exe, png, psm, chars)
                fits, n = _fits(words, frame, along, tick_pos, kind, angle != 0)
                n_labels = max(n_labels, n)
                fit = _choose(fits, kind, along)
                if fit and fit.used >= 3 and (found is None or fit.used > found.used):
                    found = fit
                if found is not None:
                    break
            if found is not None:
                break
        results.append(found)
        counts.append(n_labels)
    return Reading(results[0], results[1], counts[0], counts[1])
