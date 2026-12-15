"""Find the plot areas (graphs) in a raster plot.  Standard library only.

A graph is the rectangle spanned by the left and the bottom axis line.  Axis
lines are long, thin, axis-aligned runs of ink; a vertical line whose lower end
meets the left end of a horizontal line is a bottom left corner, and the far
ends of the two lines (or the closing top and right lines of a box) give the
rectangle.  Tick marks beside the left or bottom line tell a plot from other
rectangles (legend frames, text boxes, tables).

The input is an 8-bit grey image as `bytes`, rows packed without padding.
Thresholding is one `bytes.translate`, run finding one regex per row, columns
come from strided slices of a transposed copy.  Pixel coordinates are indices:
pixel i has its centre at i.

Developed and benchmarked in `dev/axes_extraction` (as `purepy-ticks`).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from statistics import median

__all__ = ["Params", "Rect", "detect_graphs"]


@dataclass
class Params:
    # Contrast with the background that counts as ink, tried from strong to faint
    # lines; the first level that yields a graph wins (light grey spines are ~0.19).
    levels: tuple = (0.3, 0.2, 0.12, 0.07)
    min_len: int = 0           # shortest axis line in px; 0 = 8% of the short image side
    max_thick: int = 7         # thickest line in px; wider bands are image content
    corner_tol: float = 4.0    # how far a line end may miss the corner (px)
    min_size: int = 25         # smallest graph side (px)
    min_frac: float = 1 / 6    # smallest graph side as share of the image side
    min_ticks: int = 3         # ticks needed along one edge; 0 keeps every rectangle
    refine: bool = True        # sub-pixel line positions from the ink profile


@dataclass
class Rect:
    """A graph in pixel index coordinates; `b` is the bottom, `t` the top."""

    l: float
    t: float
    r: float
    b: float
    score: float = 1.0                                 # 1 for an L, +1 per closing line
    ticks: tuple[int, int] = (0, 0)                    # tick marks along the left, bottom edge
    thick: tuple[float, float] = (1.0, 1.0)            # thickness of the left, bottom line

    def edges(self) -> tuple[float, float, float, float]:
        return (self.l, self.t, self.r, self.b)


@dataclass
class _Seg:
    pos: float      # y of a horizontal line, x of a vertical one
    a0: float       # extent along the line
    a1: float
    thick: float


def _group_runs(runs, max_thick: int) -> list[_Seg]:
    """Lines from runs `(row, start, end)` sorted by row.

    Runs in consecutive rows with the same extent form one line; bands thicker
    than *max_thick* are image content, not a line.
    """
    groups, active = [], []
    for r, s, e in runs:
        for g in active:
            if g[0][-1] == r:                        # already extended in this row
                continue
            if g[0][-1] == r - 1 and abs(g[1][-1] - s) <= 3 and abs(g[2][-1] - e) <= 3:
                g[0].append(r), g[1].append(s), g[2].append(e)
                break
        else:
            active.append(([r], [s], [e]))
        if len(active) > 64:                         # retire groups that stopped growing
            groups += [g for g in active if g[0][-1] < r - 1]
            active = [g for g in active if g[0][-1] >= r - 1]
    groups += active
    return [_Seg((g[0][0] + g[0][-1]) / 2, median(g[1]), median(g[2]), len(g[0]))
            for g in groups if len(g[0]) <= max_thick]


class _Image:
    """Grey bytes of an image and its transpose, so columns are rows too."""

    def __init__(self, grey: bytes, w: int, h: int):
        self.w, self.h, self.grey = w, h, grey
        self.grey_t = b"".join(grey[x::w] for x in range(w))
        border = (grey[:3 * w] + grey[-3 * w:]
                  + b"".join(grey[x:w * h:w] for x in (0, 1, 2, w - 3, w - 2, w - 1) if 0 <= x < w))
        self.bg = median(border)

    def table(self, thr: float) -> bytes:
        """Grey value -> 1 where it differs from the background by more than *thr*."""
        return bytes(int(abs(v - self.bg) > thr * 255) for v in range(256))

    def lines(self, p: Params, thr: float, masks):
        """(horizontal, vertical) lines of the image at contrast level *thr*."""
        pat = re.compile(b"\\x01{%d,}" % (p.min_len or max(25, int(0.08 * min(self.w, self.h)))))

        def one(mask, grey, w, h):
            runs = [(y, m.start() - y * w, m.end() - 1 - y * w)         # offsets are absolute
                    for y in range(h) for m in pat.finditer(mask, y * w, (y + 1) * w)]
            segs = _group_runs(runs, p.max_thick)
            if not p.refine:
                return segs
            out = []
            for s in segs:
                k = int(math.ceil(s.thick / 2)) + 2
                a0, a1 = int(s.a0), int(s.a1) + 1
                trim = max(1, (a1 - a0) // 5)
                n = max(a1 - a0 - 2 * trim, 1)
                ys = range(max(int(round(s.pos)) - k, 0), min(int(round(s.pos)) + k + 1, h))
                wts = [max(abs(sum(grey[y * w + a0 + trim:y * w + a1 - trim]) / n - self.bg) / 255 - 0.1, 0)
                       for y in ys]
                tot = sum(wts)
                out.append(_Seg(sum(y * q for y, q in zip(ys, wts)) / tot, s.a0, s.a1, s.thick) if tot else s)
            return out

        return one(masks[0], self.grey, self.w, self.h), one(masks[1], self.grey_t, self.h, self.w)


def _assemble(h: list[_Seg], v: list[_Seg], p: Params, shape: tuple[int, int]) -> list[Rect]:
    """Pair a left line and a bottom line that meet in a corner into rectangles."""
    height, width = shape
    min_w, min_h = max(p.min_size, p.min_frac * width), max(p.min_size, p.min_frac * height)
    over = max(12, 0.04 * min(shape))               # a tick at the corner makes a line overshoot it
    cand: list[Rect] = []
    for V in v:
        for H in h:
            tol = p.corner_tol + max(V.thick, H.thick) / 2
            dx, dy = V.pos - H.a0, V.a1 - H.pos     # > 0: the line runs past the corner
            if not (-tol <= dx <= tol + over and -tol <= dy <= tol + over):
                continue
            # Past the corner is only a tick when no other line crosses in between (else a grid).
            if dx > tol and any(V.pos - dx - tol < g.pos < V.pos - tol
                                and g.a0 <= H.pos + tol and g.a1 >= H.pos - tol for g in v):
                continue
            if dy > tol and any(H.pos + tol < g.pos < H.pos + dy + tol
                                and g.a0 <= V.pos + tol and g.a1 >= V.pos - tol for g in h):
                continue
            l, b = V.pos, H.pos
            t0, r0 = V.a0 + V.thick / 2, H.a1 - H.thick / 2
            tops = [g for g in h if abs(g.pos - t0) <= tol and g.a0 <= l + tol and g.a1 >= r0 - tol]
            rights = [g for g in v if abs(g.pos - r0) <= tol and g.a0 <= t0 + tol and g.a1 >= b - tol]
            top = min(tops, key=lambda g: abs(g.pos - t0)) if tops else None
            right = min(rights, key=lambda g: abs(g.pos - r0)) if rights else None
            t, r = (top.pos if top else t0), (right.pos if right else r0)
            if r - l < min_w or b - t < min_h:
                continue
            cand.append(Rect(l, t, r, b, 1.0 + bool(top) + bool(right), thick=(V.thick, H.thick)))
    cand.sort(key=lambda c: -c.score)
    kept: list[Rect] = []
    for c in cand:
        if not any(max(abs(a - b) for a, b in zip(c.edges(), k.edges())) <= p.corner_tol for k in kept):
            kept.append(c)
    return kept


def _edge_tick_positions(tm: bytes, w: int, h: int, pos: float, lo: float, hi: float, thick: float,
                         p: Params, max_tick: int) -> list[int]:
    """Rows of the ticks along the vertical line at column *pos* of the w x h mask *tm*.

    A tick is a thin dash of ink in the two columns beside the line, on either
    side, that stops within *max_tick* px.  A line that runs on (a gridline) is no tick.
    """
    pos, o1 = int(round(pos)), int(math.ceil((thick + 1) / 2))
    lo, hi = max(int(round(lo)), 0), min(int(round(hi)), h)
    best: list[int] = []
    for sign in (-1, 1):
        c1, c2 = pos + sign * o1, pos + sign * (o1 + 1)
        if not (0 <= c1 < w and 0 <= c2 < w) or hi <= lo:
            continue
        col1 = tm[lo * w + c1:(hi - 1) * w + c1 + 1:w]
        col2 = tm[lo * w + c2:(hi - 1) * w + c2 + 1:w]
        both = bytes(a & b for a, b in zip(col1, col2))
        found = []
        for m in re.finditer(b"\\x01+", both):
            if m.end() - m.start() > p.max_thick:
                continue
            y, c, run = int(round((m.start() + m.end() - 1) / 2)) + lo, c1, 0
            while 0 <= c < w and tm[y * w + c] and run <= max_tick:
                c, run = c + sign, run + 1
            if run <= max_tick:
                found.append(y)
        if len(found) > len(best):
            best = found
    return best


def _edge_ticks(tm: bytes, w: int, h: int, pos: float, lo: float, hi: float, thick: float,
                p: Params, max_tick: int) -> int:
    """How many ticks lie along the vertical line at column *pos* (see `_edge_tick_positions`)."""
    return len(_edge_tick_positions(tm, w, h, pos, lo, hi, thick, p, max_tick))


def tick_positions(grey: bytes, width: int, height: int, edges: tuple[float, float, float, float],
                   params: Params | None = None) -> tuple[list[int], list[int]]:
    """Tick marks along the left and bottom edge of the graph *edges* = (l, t, r, b).

    Returns the pixel rows of the ticks on the left edge and the pixel columns
    of those on the bottom edge, each in increasing order; empty where there
    are none.  Edges are pixel indices, like `Rect.edges`.
    """
    p = params or Params()
    if width < 8 or height < 8 or len(grey) < width * height:
        return [], []
    img = _Image(grey, width, height)
    l, t, r, b = edges
    max_tick = max(12, int(0.04 * min(width, height)))
    best: tuple[list[int], list[int]] = ([], [])
    for thr in p.levels:
        tick = img.table(0.5 * thr)
        tm, tm_t = grey.translate(tick), img.grey_t.translate(tick)
        for thick in (1.0, 2.0, 3.0):                  # the line width is not known here
            left = _edge_tick_positions(tm, width, height, l, t - 1, b + 2, thick, p, max_tick)
            bottom = _edge_tick_positions(tm_t, height, width, b, l - 1, r + 2, thick, p, max_tick)
            if len(left) + len(bottom) > len(best[0]) + len(best[1]):
                best = (left, bottom)
        if max(len(best[0]), len(best[1])) >= p.min_ticks:
            break
    return sorted(best[0]), sorted(best[1])


def _reading_order(rects: list[Rect], height: int) -> list[Rect]:
    """Top to bottom, and left to right among graphs whose tops roughly agree."""
    out, row = [], []
    for r in sorted(rects, key=lambda r: r.t):
        if row and r.t - row[0].t > 0.05 * height:
            out += sorted(row, key=lambda x: x.l)
            row = []
        row.append(r)
    return out + sorted(row, key=lambda x: x.l)


def detect_graphs(grey: bytes, width: int, height: int, params: Params | None = None) -> list[Rect]:
    """The graphs in an 8-bit grey image, in reading order; [] when there are none.

    *grey* holds `height` rows of `width` bytes each, without row padding.
    """
    p = params or Params()
    if width < 8 or height < 8 or len(grey) < width * height:
        return []
    img = _Image(grey, width, height)
    for thr in p.levels:
        table, tick = img.table(thr), img.table(0.5 * thr)  # faint ticks: partial coverage
        lines = img.lines(p, thr, (grey.translate(table), img.grey_t.translate(table)))
        rects = _assemble(*lines, p, (height, width))
        if p.min_ticks:
            tm, tm_t = grey.translate(tick), img.grey_t.translate(tick)
            max_tick = max(12, int(0.04 * min(width, height)))
            for r in rects:
                l, t, rr, b = r.edges()
                r.ticks = (_edge_ticks(tm, width, height, l, t - 1, b + 2, r.thick[0], p, max_tick),
                           _edge_ticks(tm_t, height, width, b, l - 1, rr + 2, r.thick[1], p, max_tick))
            rects = [r for r in rects if max(r.ticks) >= p.min_ticks]
        if rects:
            return _reading_order(rects, height)
    return []
