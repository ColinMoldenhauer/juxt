"""Axes (graph) detectors: find the plot-area rectangles of a figure image.

Every detector extracts axis-aligned line segments (0 and 90 degrees only) and
hands them to the same `assemble`, which closes L-shaped corners into
rectangles; they differ in how the lines are found:

    runs   longest run-length per row/column, thin runs stacked      numpy
    morph  morphological opening with 1xL / Lx1 kernels              scipy
    hough  probabilistic Hough restricted to theta = 0, 90           scikit-image
    lsd    line segment detector, filtered to 0/90 degrees           opencv

`+ticks` (applied to each) keeps a rectangle only if it carries a row of tick
marks along the left or the bottom edge: the regular structure that a legend
frame, a text box or a table border lacks.

Positions are pixel index coordinates (the centre of pixel i is at i).
"""
from __future__ import annotations

import importlib.util
import math
from dataclasses import dataclass, field, replace

import numpy as np


@dataclass
class Seg:
    """An axis-aligned line: its position across, and its extent along."""
    pos: float
    a0: float
    a1: float
    thick: float = 1.0


@dataclass
class Rect:
    l: float
    t: float
    r: float
    b: float
    score: float = 1.0
    info: dict = field(default_factory=dict)

    def edges(self) -> tuple[float, float, float, float]:
        return self.l, self.t, self.r, self.b


@dataclass
class Params:
    ink_thr: float = 0.3         # difference to the background that counts as ink
    auto: bool = True            # try `levels` from strong to faint lines, first one with a graph wins
    levels: tuple = (0.3, 0.2, 0.12, 0.07)
    min_len: int = 0             # shortest line (px); 0 = 8% of the short image side
    max_thick: int = 7           # thickest line (px); wider bands are image content
    corner_tol: float = 4.0      # how far a line end may miss the corner (px)
    min_size: int = 25           # smallest graph side (px)
    min_frac: float = 1 / 6      # smallest graph side as share of the image side (0 = off)
    refine: bool = True          # sub-pixel line positions from the ink profile
    neutral: bool = False        # lines from unsaturated ink only (black/grey/white), not bars or images
    neutral_chroma: float = 0.12 # largest colour saturation that still counts as neutral
    tick_thr: float = 0.15       # ink that counts as tick: thin anti-aliased dashes are faint
    min_ticks: int = 3           # ticks needed along one edge by the `+ticks` filter


# ── shared preprocessing ─────────────────────────────────────────────────────

def ink_map(rgb: np.ndarray, p: "Params | None" = None) -> np.ndarray:
    """0..1 distance of every pixel to the background (median of the border).

    With `Params.neutral`, coloured pixels count as no ink, which keeps filled
    bars, images and data lines from merging with the (usually black or grey)
    axis lines they touch.
    """
    ring = np.concatenate([rgb[:3].reshape(-1, 3), rgb[-3:].reshape(-1, 3),
                           rgb[:, :3].reshape(-1, 3), rgb[:, -3:].reshape(-1, 3)])
    bg = np.median(ring, axis=0)
    ink = np.abs(rgb.astype(np.int16) - bg).max(axis=2) / 255.0
    if p is not None and p.neutral:
        chroma = (rgb.max(axis=2).astype(np.int16) - rgb.min(axis=2)) / 255.0
        ink = np.where(chroma <= p.neutral_chroma, ink, 0.0)
    return ink


def _min_len_hw(h: int, w: int, p: Params) -> int:
    return p.min_len or max(25, int(0.08 * min(h, w)))


def _min_len(ink: np.ndarray, p: Params) -> int:
    return _min_len_hw(*ink.shape, p)


# ── line extractors; each returns (hsegs, vsegs) ─────────────────────────────
# hseg: pos = y, a0..a1 = x extent.   vseg: pos = x, a0..a1 = y extent.

def _row_runs(row: np.ndarray, min_len: int):
    d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
    s, e = np.flatnonzero(d == 1), np.flatnonzero(d == -1) - 1
    keep = (e - s + 1) >= min_len
    return s[keep], e[keep]


def _group_runs(runs, max_thick: int) -> list[Seg]:
    """Lines from runs `(row, start, end)` sorted by row: runs in consecutive rows
    with the same extent form one line; bands thicker than *max_thick* are no line."""
    groups, active = [], []
    for r, s, e in runs:
        for g in active:
            if g["rows"][-1] == r:                  # same row: cannot continue this group
                continue
            if abs(g["s"][-1] - s) <= 3 and abs(g["e"][-1] - e) <= 3 and g["rows"][-1] == r - 1:
                g["rows"].append(r), g["s"].append(s), g["e"].append(e)
                break
        else:
            active.append({"rows": [r], "s": [s], "e": [e]})
        if len(active) > 64:                        # retire groups that stopped growing
            groups += [g for g in active if g["rows"][-1] < r - 1]
            active = [g for g in active if g["rows"][-1] >= r - 1]
    groups += active
    return [Seg((g["rows"][0] + g["rows"][-1]) / 2, float(np.median(g["s"])), float(np.median(g["e"])),
                len(g["rows"])) for g in groups if len(g["rows"]) <= max_thick]


def _stack_runs(F: np.ndarray, min_len: int, max_thick: int) -> list[Seg]:
    """Horizontal lines of the boolean image F."""
    runs = []
    for r in range(F.shape[0]):
        s_arr, e_arr = _row_runs(F[r], min_len)
        runs += [(r, int(s), int(e)) for s, e in zip(s_arr, e_arr)]
    return _group_runs(runs, max_thick)


def detect_runs(ink, p: Params, rgb=None):
    F, L = ink > p.ink_thr, _min_len(ink, p)
    return _stack_runs(F, L, p.max_thick), _stack_runs(F.T, L, p.max_thick)


class PureImage:
    """An image as `bytes` plus everything the stdlib-only extractor needs.

    `rgb` is turned into 8-bit grey at the boundary only (in juxt that is
    QImage.Format_Grayscale8); from there on it is `bytes`, `re` and `sum`.
    Thresholding is one `bytes.translate`, run finding one regex per row, columns
    come from strided slices of the transposed copy.
    """

    def __init__(self, rgb: np.ndarray, p: Params):
        from statistics import median
        self.h, self.w = rgb.shape[:2]
        H, W = self.h, self.w
        g = (rgb[..., :3] @ np.array([0.299, 0.587, 0.114])).round().astype(np.uint8).tobytes()
        border = g[:3 * W] + g[-3 * W:] + b"".join(g[x::W] for x in (0, 1, 2, W - 3, W - 2, W - 1))
        self.bg = median(border)
        table = lambda thr: bytes(int(abs(i - self.bg) > thr * 255) for i in range(256))
        transpose = lambda m: b"".join(m[x::W] for x in range(W))
        self.grey, self.grey_t = g, transpose(g)
        self.mask = g.translate(table(p.ink_thr))                # 1 = ink
        self.mask_t = transpose(self.mask)
        self.tick = g.translate(table(p.tick_thr))               # 1 = faint ink, for ticks
        self.tick_t = transpose(self.tick)

    def lines(self, p: Params):
        import re
        pat = re.compile(b"\x01{%d,}" % _min_len_hw(self.h, self.w, p))

        def one(m, grey, w, h):
            runs = [(y, mm.start() - y * w, mm.end() - 1 - y * w)      # offsets are absolute
                    for y in range(h) for mm in pat.finditer(m, y * w, (y + 1) * w)]
            segs = _group_runs(runs, p.max_thick)
            if not p.refine:
                return segs
            out = []
            for s in segs:
                k = int(math.ceil(s.thick / 2)) + 2
                a0, a1 = int(s.a0), int(s.a1) + 1
                trim = max(1, (a1 - a0) // 5)
                ys = range(max(int(round(s.pos)) - k, 0), min(int(round(s.pos)) + k + 1, h))
                wts = [max(abs(sum(grey[y * w + a0 + trim:y * w + a1 - trim]) / max(a1 - a0 - 2 * trim, 1) - self.bg) / 255 - 0.1, 0)
                       for y in ys]
                out.append(Seg(sum(y * q for y, q in zip(ys, wts)) / sum(wts), s.a0, s.a1, s.thick) if sum(wts) else s)
            return out

        return one(self.mask, self.grey, self.w, self.h), one(self.mask_t, self.grey_t, self.h, self.w)

    @staticmethod
    def _edge_ticks(tm: bytes, w: int, h: int, pos: float, lo: float, hi: float, thick: float,
                    p: Params, max_tick: int) -> int:
        """Ticks along the vertical line at column *pos* of the w x h mask *tm*."""
        import re
        pos, o1 = int(round(pos)), int(math.ceil((thick + 1) / 2))
        lo, hi = max(int(round(lo)), 0), min(int(round(hi)), h)
        best = 0
        for sign in (-1, 1):
            c1, c2 = pos + sign * o1, pos + sign * (o1 + 1)
            if not (0 <= c1 < w and 0 <= c2 < w) or hi <= lo:
                continue
            col1 = tm[lo * w + c1:(hi - 1) * w + c1 + 1:w]
            col2 = tm[lo * w + c2:(hi - 1) * w + c2 + 1:w]
            both = bytes(a & b for a, b in zip(col1, col2))
            n = 0
            for m in re.finditer(b"\x01+", both):
                if m.end() - m.start() > p.max_thick:
                    continue
                y, c, run = int(round((m.start() + m.end() - 1) / 2)) + lo, c1, 0
                while 0 <= c < w and tm[y * w + c] and run <= max_tick:
                    c, run = c + sign, run + 1
                n += run <= max_tick
            best = max(best, n)
        return best

    def count_ticks(self, rect: Rect, p: Params) -> tuple[int, int]:
        max_tick = max(12, int(0.04 * min(self.h, self.w)))
        l, t, r, b = rect.edges()
        return (self._edge_ticks(self.tick, self.w, self.h, l, t - 1, b + 2, rect.info.get("tv", 1), p, max_tick),
                self._edge_ticks(self.tick_t, self.h, self.w, b, l - 1, r + 2, rect.info.get("th", 1), p, max_tick))

    def tick_filter(self, rects: list[Rect], p: Params) -> list[Rect]:
        out = []
        for r in rects:
            r.info["ticks"] = self.count_ticks(r, p)
            if max(r.info["ticks"]) >= p.min_ticks:
                out.append(r)
        return out


def detect_purepy(ink, p: Params, rgb=None):
    return PureImage(rgb, p).lines(p)


def detect_morph(ink, p: Params, rgb=None):
    from scipy import ndimage
    F, L = ink > p.ink_thr, _min_len(ink, p)
    out = []
    for A, kernel in ((F, np.ones((1, L), bool)), (F.T, np.ones((1, L), bool))):
        opened = ndimage.binary_opening(A, structure=kernel)
        lab, _ = ndimage.label(opened, structure=np.ones((3, 3)))
        segs = []
        for k, (sy, sx) in enumerate(ndimage.find_objects(lab), start=1):
            thick = sy.stop - sy.start
            if thick > p.max_thick:
                continue
            rows = np.flatnonzero((lab[sy, sx] == k).any(axis=1)) + sy.start
            segs.append(Seg(float(rows.mean()), float(sx.start), float(sx.stop - 1), thick))
        out.append(segs)
    return out[0], out[1]


def detect_hough(ink, p: Params, rgb=None):
    from skimage.transform import probabilistic_hough_line
    F, L = ink > p.ink_thr, _min_len(ink, p)
    lines = probabilistic_hough_line(F, threshold=10, line_length=L, line_gap=3,
                                     theta=np.array([0.0, math.pi / 2]), rng=0)
    h, v = [], []
    for (x0, y0), (x1, y1) in lines:
        if y0 == y1:
            h.append(Seg(float(y0), float(min(x0, x1)), float(max(x0, x1))))
        elif x0 == x1:
            v.append(Seg(float(x0), float(min(y0, y1)), float(max(y0, y1))))
    return merge(h, 2.0, 4.0, p.max_thick), merge(v, 2.0, 4.0, p.max_thick)


def detect_lsd(ink, p: Params, rgb=None):
    import cv2
    gray = (255 - np.clip(ink, 0, 1) * 255).astype(np.uint8)
    lines = cv2.createLineSegmentDetector(cv2.LSD_REFINE_STD).detect(gray)[0]
    h, v = [], []
    tol = math.tan(math.radians(1.5))
    for x0, y0, x1, y1 in ([] if lines is None else lines.reshape(-1, 4)):   # (N,1,4) in 4.x, (N,4) in 5.x
        dx, dy = x1 - x0, y1 - y0
        if abs(dy) <= tol * abs(dx):
            h.append(Seg((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
        elif abs(dx) <= tol * abs(dy):
            v.append(Seg((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    # LSD returns both edges of a thick line, ~1 px apart: merge into the centre line
    L = 0.5 * _min_len(ink, p)
    return ([s for s in merge(h, 2.5, 4.0, p.max_thick) if s.a1 - s.a0 >= L],
            [s for s in merge(v, 2.5, 4.0, p.max_thick) if s.a1 - s.a0 >= L])


def merge(segs: list[Seg], pos_tol: float, gap: float, max_thick: float) -> list[Seg]:
    """Cluster parallel segments by position, union those overlapping along the line."""
    out = []
    segs = sorted(segs, key=lambda s: s.pos)
    i = 0
    while i < len(segs):
        j = i
        while j + 1 < len(segs) and segs[j + 1].pos - segs[i].pos <= pos_tol:
            j += 1
        cluster = sorted(segs[i:j + 1], key=lambda s: s.a0)
        cur = [cluster[0]]
        for s in cluster[1:]:
            if s.a0 <= max(c.a1 for c in cur) + gap:
                cur.append(s)
            else:
                out.append(_union(cur))
                cur = [s]
        out.append(_union(cur))
        i = j + 1
    return [s for s in out if s.thick <= max_thick]


def _union(cur: list[Seg]) -> Seg:
    w = np.array([max(c.a1 - c.a0, 1.0) for c in cur])
    pos = np.array([c.pos for c in cur])
    return Seg(float((pos * w).sum() / w.sum()), min(c.a0 for c in cur), max(c.a1 for c in cur),
               float(pos.max() - pos.min() + 1))


# ── sub-pixel refinement ─────────────────────────────────────────────────────

def refine(ink: np.ndarray, segs: list[Seg], horizontal: bool) -> list[Seg]:
    """Move each line to the centre of gravity of its ink profile across the line."""
    A = ink if horizontal else ink.T
    out = []
    for s in segs:
        k = int(math.ceil(s.thick / 2)) + 2
        c0 = int(round(s.pos))
        r0, r1 = max(c0 - k, 0), min(c0 + k + 1, A.shape[0])
        a0, a1 = int(s.a0), int(s.a1) + 1
        trim = max(1, (a1 - a0) // 5)                           # keep clear of the corners
        prof = A[r0:r1, a0 + trim:a1 - trim].mean(axis=1) if a1 - a0 > 2 * trim else A[r0:r1, a0:a1].mean(axis=1)
        w = np.clip(prof - 0.1, 0, None)
        out.append(Seg(float((np.arange(r0, r1) * w).sum() / w.sum()), s.a0, s.a1, s.thick)
                   if w.sum() > 0 else s)
    return out


# ── assembly: L-shaped corners -> rectangles ─────────────────────────────────

def assemble(h: list[Seg], v: list[Seg], p: Params, shape: tuple[int, int]) -> list[Rect]:
    """A left line ending where a bottom line starts spans a graph.

    The bottom-left corner is where the vertical line's lower end meets the
    horizontal line's left end.  The top and right edges are the closing lines
    (a box) when there are any, else the far ends of the two lines, pulled in by
    half a line width because spines project past the corner.  A closed box
    scores higher than an L.
    """
    cand: list[Rect] = []
    min_w = max(p.min_size, p.min_frac * shape[1])          # a graph is a sizeable part of the image
    min_h = max(p.min_size, p.min_frac * shape[0])
    over = max(12, 0.04 * min(shape))                       # a tick at the corner makes a line overshoot it
    for V in v:
        for H in h:
            tol = p.corner_tol + max(V.thick, H.thick) / 2
            dx, dy = V.pos - H.a0, V.a1 - H.pos                     # > 0: the line runs past the corner
            if not (-tol <= dx <= tol + over and -tol <= dy <= tol + over):
                continue
            # past the corner is only a tick when no other line crosses in between (else it is a grid)
            if dx > tol and any(V.pos - dx - tol < g.pos < V.pos - tol and g.a0 <= H.pos + tol and g.a1 >= H.pos - tol for g in v):
                continue
            if dy > tol and any(H.pos + tol < g.pos < H.pos + dy + tol and g.a0 <= V.pos + tol and g.a1 >= V.pos - tol for g in h):
                continue
            l, b = V.pos, H.pos
            t0, r0 = V.a0 + V.thick / 2, H.a1 - H.thick / 2
            tops = [g for g in h if abs(g.pos - t0) <= tol and g.a0 <= l + tol and g.a1 >= r0 - tol]
            rights = [g for g in v if abs(g.pos - r0) <= tol and g.a0 <= t0 + tol and g.a1 >= b - tol]
            top = min(tops, key=lambda g: abs(g.pos - t0)) if tops else None
            right = min(rights, key=lambda g: abs(g.pos - r0)) if rights else None
            t = top.pos if top else t0
            r = right.pos if right else r0
            if r - l < min_w or b - t < min_h:
                continue
            cand.append(Rect(l, t, r, b, 1.0 + bool(top) + bool(right),
                             {"closed": (bool(top), bool(right)), "tv": V.thick, "th": H.thick}))
    cand.sort(key=lambda c: -c.score)
    kept: list[Rect] = []
    for c in cand:
        if not any(max(abs(a - b) for a, b in zip(c.edges(), k.edges())) <= p.corner_tol for k in kept):
            kept.append(c)
    return kept


# ── tick filter ──────────────────────────────────────────────────────────────

def _groups(mask: np.ndarray, max_len: int) -> list[float]:
    """Centres of the thin runs of True in *mask*."""
    d = np.diff(np.concatenate(([0], mask.astype(np.int8), [0])))
    return [(s + e - 1) / 2 for s, e in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)) if e - s <= max_len]


def _edge_ticks(A: np.ndarray, pos: float, lo: float, hi: float, thick: float, p: Params, max_tick: int) -> int:
    """Ticks along a vertical line at column *pos* of A, rows lo..hi.

    A tick is a thin dash of ink in the two columns next to the line, on
    either side, that stops within *max_tick* pixels.  A line that runs on
    (a gridline, a table row) is no tick.
    """
    H, W = A.shape
    pos = int(round(pos))
    o1 = int(math.ceil((thick + 1) / 2))                   # first pixel beside the line
    lo, hi = max(int(round(lo)), 0), min(int(round(hi)), H)
    best = 0
    for sign in (-1, 1):
        c1, c2 = pos + sign * o1, pos + sign * (o1 + 1)
        if not (0 <= c1 < W and 0 <= c2 < W) or hi <= lo:
            continue
        mask = (A[lo:hi, c1] > p.tick_thr) & (A[lo:hi, c2] > p.tick_thr)
        n = 0
        for centre in _groups(mask, p.max_thick):
            y, c, run = int(round(centre)) + lo, c1, 0
            while 0 <= c < W and A[y, c] > p.tick_thr and run <= max_tick:
                c, run = c + sign, run + 1
            n += run <= max_tick
        best = max(best, n)
    return best


def count_ticks(ink: np.ndarray, rect: Rect, p: Params) -> tuple[int, int]:
    """Tick marks along the left and the bottom edge of *rect*."""
    max_tick = max(12, int(0.04 * min(ink.shape)))
    l, t, r, b = rect.edges()
    return (_edge_ticks(ink, l, t - 1, b + 2, rect.info.get("tv", 1), p, max_tick),
            _edge_ticks(ink.T, b, l - 1, r + 2, rect.info.get("th", 1), p, max_tick))


def tick_filter(ink: np.ndarray, rects: list[Rect], p: Params) -> list[Rect]:
    out = []
    for r in rects:
        nl, nb = count_ticks(ink, r, p)
        r.info["ticks"] = (nl, nb)
        if max(nl, nb) >= p.min_ticks:
            out.append(r)
    return out


# ── registry ─────────────────────────────────────────────────────────────────

EXTRACTORS = {
    "purepy": (detect_purepy, None),
    "runs": (detect_runs, None),
    "morph": (detect_morph, "scipy"),
    "hough": (detect_hough, "skimage"),
    "lsd": (detect_lsd, "cv2"),
}


# Refine sub-pixel positions themselves (and work without numpy arrays).
STDLIB_ONLY = {"purepy"}


def available() -> dict[str, bool]:
    return {name: dep is None or importlib.util.find_spec(dep) is not None
            for name, (_, dep) in EXTRACTORS.items()}


def algorithms() -> list[str]:
    """Every extractor, plain and with the tick filter, that can run here."""
    return [n + suffix for n, ok in available().items() if ok for suffix in ("", "-ticks")]


def detect(name: str, rgb: np.ndarray, p: Params | None = None) -> list[Rect]:
    """Graphs in *rgb*.  Light grey spines need a lower ink threshold than black ones,
    so with `Params.auto` the contrast levels are tried from strong to faint."""
    p = p or Params()
    for thr in (p.levels if p.auto else (p.ink_thr,)):
        rects = _detect_at(name, rgb, replace(p, ink_thr=thr, tick_thr=0.5 * thr))
        if rects:
            return rects
    return []


def _detect_at(name: str, rgb: np.ndarray, p: Params) -> list[Rect]:
    base, ticks = name.removesuffix("-ticks"), name.endswith("-ticks")
    shape = rgb.shape[:2]
    if base == "purepy":
        img = PureImage(rgb, p)
        rects = assemble(*img.lines(p), p, shape)
        return img.tick_filter(rects, p) if ticks else rects
    ink = ink_map(rgb, p)
    h, v = EXTRACTORS[base][0](ink, p, rgb)
    if p.refine:
        h, v = refine(ink, h, True), refine(ink, v, False)
    rects = assemble(h, v, p, shape)
    return tick_filter(ink, rects, p) if ticks else rects
