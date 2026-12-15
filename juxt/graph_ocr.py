"""Read the data range of a graph from the numbers printed at its ticks.

The labels beside the left and bottom edge of a plot area are read with
`tesseract` (an optional external program, looked up on PATH).  Each label
gives one (pixel, value) pair; a robust fit tells a linear axis from a log axis
and drops misread labels.  Nothing here depends on Qt: the viewer hands in a
function that cuts a strip out of the image as PNG bytes.
"""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

PAD = 12                      # white margin around a strip, in upscaled pixels (tesseract likes room)
MIN_CONF = 40                 # words below this tesseract confidence are ignored
WHITELIST = "0123456789.-+eE"
TIMEOUT = 30                  # seconds per tesseract run
INK = 48                      # grey levels off the background that count as ink
MAX_TICK = 25                 # longest tick mark that is cut off, in pixels

_MINUS = str.maketrans({"−": "-", "‒": "-", "–": "-", "—": "-"})
_NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")


class OcrError(RuntimeError):
    """tesseract ran but failed, or could not be run."""


def find_tesseract() -> str | None:
    """Path of the `tesseract` program on the current PATH, or None."""
    return shutil.which("tesseract")


@dataclass
class Word:
    """A recognised word; the centre is in image pixels."""

    text: str
    conf: float
    cx: float
    cy: float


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


def parse_tsv(tsv: str, x0: float, y0: float, scale: float) -> list[Word]:
    """Words of tesseract's TSV output, mapped from strip pixels back to the image.

    *x0*, *y0* is where the strip started in the image, *scale* how much it
    was enlarged.
    """
    words = []
    for line in tsv.splitlines()[1:]:
        c = line.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        try:
            left, top, w, h, conf = int(c[6]), int(c[7]), int(c[8]), int(c[9]), float(c[10])
        except ValueError:
            continue
        words.append(Word(c[11].strip(), conf,
                          x0 + (left + w / 2 - PAD) / scale,
                          y0 + (top + h / 2 - PAD) / scale))
    return words


def ocr_words(exe: str, png: bytes, x0: float, y0: float, scale: float, psm: int = 6) -> list[Word]:
    """Run *exe* on the PNG *png* and return its words (see `parse_tsv`).

    *psm* is tesseract's page segmentation mode: 6 reads a block of lines, 11 sparse text.
    """
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    with tempfile.TemporaryDirectory(prefix="juxt-ocr-") as d:
        path = Path(d) / "strip.png"
        path.write_bytes(png)
        cmd = [exe, str(path), "stdout", "--psm", str(psm), "--dpi", "300",
               "-c", f"tessedit_char_whitelist={WHITELIST}", "tsv"]
        try:
            run = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT,
                                 creationflags=flags, env={**os.environ, "OMP_THREAD_LIMIT": "1"})
        except (OSError, subprocess.TimeoutExpired) as e:
            raise OcrError(f"could not run tesseract: {e}") from e
    if run.returncode != 0:
        raise OcrError(f"tesseract failed ({run.returncode}): {run.stderr.strip()[:200]}")
    return parse_tsv(run.stdout, x0, y0, scale)


@dataclass
class AxisFit:
    """pixel -> value of one axis: linear, or linear in log10(value)."""

    log: bool
    slope: float        # model units per pixel
    intercept: float    # model value at pixel 0
    used: int           # labels that agree with the fit
    total: int          # labels offered
    rms: float          # pixel error of the labels that agree

    def value_at(self, pix: float) -> float:
        m = self.intercept + self.slope * pix
        return 10 ** m if self.log else m


def fit_axis(points: list[tuple[float, float]], min_points: int = 3) -> AxisFit | None:
    """Fit (pixel, value) labels with a linear and a log10 axis; keep the better.

    Every pair of labels proposes a line.  The one most labels sit on (within a
    few pixels) wins, and is then refined by least squares over those labels, so
    a misread label does not matter.  At least *min_points* and half of all
    labels must agree.  Ties go to the linear axis.
    """
    best, best_key = None, None
    pts = sorted(set(points))
    if len(pts) < min_points:
        return None
    span = pts[-1][0] - pts[0][0]
    tol = 2.0 + 0.004 * span
    for log in (False, True):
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


@dataclass
class Reading:
    """What the labels of one plot area say; an axis is None where nothing fit."""

    x: AxisFit | None
    y: AxisFit | None
    x_labels: int       # numbers found along the bottom edge
    y_labels: int       # numbers found along the left edge


def read_axes(exe: str, rect: tuple[float, float, float, float], size: tuple[int, int], grey: bytes,
              strip: Callable[[tuple[int, int, int, int], int], bytes]) -> Reading:
    """Read the tick labels around the plot area *rect* = (left, top, right, bottom).

    *grey* is the image as packed 8-bit grey of *size* = (width, height), used to
    find the tick marks.  *strip(box, scale)* returns the part *box* = (x0, y0,
    x1, y1) of the image enlarged by *scale* and padded with `PAD` white pixels,
    as PNG bytes.
    """
    l, t, r, b = rect
    width, height = size
    scale = 3
    fits, counts = [], []

    # Labels left of the plot area give the y axis, those below it the x axis.
    y0, y1 = max(0, int(t) - 10), min(height, int(b) + 10)
    x1 = int(l) - 2
    left_box = (max(0, x1 - 400), y0, x1, y1)
    if left_box[2] - left_box[0] >= 8 and left_box[3] - left_box[1] >= 8:
        left_box = (*left_box[:2], trim_left_ticks(grey, width, left_box, (max(0, int(t)), min(height, int(b)))), left_box[3])
    bx0, bx1 = max(0, int(l) - 30), min(width, int(r) + 30)
    by0 = int(b) + 2
    bottom_box = (bx0, by0, bx1, min(height, by0 + max(40, int(0.1 * height))))
    if bottom_box[2] - bottom_box[0] >= 8 and bottom_box[3] - bottom_box[1] >= 8:
        bottom_box = (bx0, trim_bottom_ticks(grey, width, bottom_box, (int(l) + 2, int(r) - 1)), bx1, bottom_box[3])

    for box, along in ((bottom_box, 0), (left_box, 1)):
        if box[2] - box[0] < 8 or box[3] - box[1] < 8:
            fits.append(None)
            counts.append(0)
            continue
        png = strip(box, scale)
        for psm in (6, 11):                         # a block of lines first, then sparse text
            words = ocr_words(exe, png, box[0], box[1], scale, psm)
            pts = [((w.cx, w.cy)[along], v) for w in words
                   if w.conf >= MIN_CONF and (v := parse_number(w.text)) is not None]
            if len(pts) >= 3:
                break
        counts.append(len(pts))
        fits.append(fit_axis(pts))
    return Reading(fits[0], fits[1], counts[0], counts[1])
