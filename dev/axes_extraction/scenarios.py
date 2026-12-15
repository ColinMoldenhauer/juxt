"""Synthetic test figures with known ground truth, and loading of annotated real ones.

A *graph* is the plot area (the axes box): the rectangle between the (0,0) and
(1,1) corners, as juxt's `:add-graph` marks it.  Rectangles are `(l, t, r, b)`
in pixel *index* coordinates: the centre of pixel i is at i, y grows downwards.
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib
import matplotlib.style
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

RectT = tuple[float, float, float, float]


@dataclass
class Case:
    """One input image with what it should (and need not) yield."""
    scenario: str
    variant: str
    rgb: np.ndarray                                   # H x W x 3, uint8
    gt: list[RectT]                                   # graphs that must be found
    ignore: list[RectT] = field(default_factory=list)  # real frames that are no graph (colorbars)
    note: str = ""

    @property
    def name(self) -> str:
        return f"{self.scenario}_{self.variant}"


# ── rendering helpers ────────────────────────────────────────────────────────

def _fig(w: float, h: float, dpi: int) -> Figure:
    fig = Figure(figsize=(w, h), dpi=dpi)
    FigureCanvasAgg(fig)
    return fig


def _bbox(ax, height: int) -> RectT:
    """The axes box in index coordinates (matplotlib's origin is bottom left)."""
    bb = ax.get_window_extent()
    return (bb.x0 - 0.5, height - bb.y1 - 0.5, bb.x1 - 0.5, height - bb.y0 - 0.5)


def _raster(fig: Figure, graphs, ignore=()) -> tuple[np.ndarray, list[RectT], list[RectT]]:
    fig.canvas.draw()
    rgb = np.asarray(fig.canvas.buffer_rgba())[..., :3].copy()
    h = rgb.shape[0]
    return rgb, [_bbox(a, h) for a in graphs], [_bbox(a, h) for a in ignore]


def _wiggle(rng, n=80):
    x = np.linspace(0, 10, n)
    return x, np.sin(x * rng.uniform(0.6, 1.6)) + 0.15 * rng.normal(size=n)


def _labels(ax, rng, title=True):
    ax.set_xlabel("time [d]")
    ax.set_ylabel("value")
    if title:
        ax.set_title(f"run {rng.integers(10, 99)}")


def _size(rng, w=(5.0, 7.0), h=(3.5, 5.0)):
    return rng.uniform(*w), rng.uniform(*h)


# ── scenarios: each returns (rgb, graphs, ignore, note) ──────────────────────

def single(rng):
    fig = _fig(*_size(rng), 100)
    ax = fig.add_subplot()
    ax.plot(*_wiggle(rng))
    _labels(ax, rng)
    fig.tight_layout()
    return _raster(fig, [ax])


def single_open(rng):
    fig = _fig(*_size(rng), 100)
    ax = fig.add_subplot()
    ax.plot(*_wiggle(rng))
    ax.spines[["top", "right"]].set_visible(False)
    _labels(ax, rng)
    fig.tight_layout()
    return _raster(fig, [ax])


def inward(rng):
    fig = _fig(*_size(rng), 100)
    ax = fig.add_subplot()
    ax.plot(*_wiggle(rng), lw=2)
    ax.tick_params(direction="in", top=True, right=True, length=6, width=1.2)
    for s in ax.spines.values():
        s.set_linewidth(1.5)
    _labels(ax, rng)
    fig.tight_layout()
    return _raster(fig, [ax])


def grid(rng):
    fig = _fig(*_size(rng), 100)
    ax = fig.add_subplot()
    ax.plot(*_wiggle(rng))
    ax.minorticks_on()
    ax.grid(True, which="both", color="0.35", lw=1.0)
    _labels(ax, rng)
    fig.tight_layout()
    return _raster(fig, [ax])


def subplots(rng):
    fig = _fig(*_size(rng, (7, 9), (5, 7)), 100)
    axs = fig.subplots(2, 2)
    for ax in axs.flat:
        ax.plot(*_wiggle(rng))
        _labels(ax, rng, title=False)
    fig.tight_layout()
    return _raster(fig, list(axs.flat))


def faint(rng):
    """Despined stacked panels, light grey spines and gridlines on an off-white ground."""
    ground, spine = "#fcfcfb", "#cccbc2"
    fig = _fig(*_size(rng, (8, 10), (4.5, 6)), 100)
    fig.set_facecolor(ground)
    axs = fig.subplots(2, 1, sharex=True, gridspec_kw={"height_ratios": [3, 1.3], "hspace": 0.12})
    for ax in axs:
        ax.set_facecolor(ground)
        ax.plot(*_wiggle(rng), lw=1.2)
        ax.grid(color="#e4e4e0", lw=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(spine)
            ax.spines[side].set_linewidth(1.5)
        ax.tick_params(color=spine)
    axs[1].set_xlabel("time [d]")
    axs[0].set_ylabel("value")
    fig.tight_layout()
    return _raster(fig, list(axs))


def touching(rng):
    """Shared borders (hspace=0): the left spines merge into one long line."""
    fig = _fig(5.5, 6.5, 100)
    axs = fig.subplots(3, 1, sharex=True, gridspec_kw={"hspace": 0})
    for ax in axs:
        ax.plot(*_wiggle(rng))
    axs[-1].set_xlabel("time [d]")
    return _raster(fig, list(axs))


def joint(rng):
    fig = _fig(6.5, 6.5, 100)
    gs = fig.add_gridspec(2, 2, width_ratios=[4, 1], height_ratios=[1, 4], hspace=0.05, wspace=0.05)
    main, top, right = fig.add_subplot(gs[1, 0]), fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[1, 1])
    x, y = rng.normal(size=(2, 300))
    main.scatter(x, y, s=8)
    top.hist(x, 20)
    right.hist(y, 20, orientation="horizontal")
    return _raster(fig, [main, top, right])


def imshow_cbar(rng):
    fig = _fig(*_size(rng, (6, 7.5), (4, 5)), 100)
    ax = fig.add_subplot()
    im = ax.imshow(rng.normal(size=(24, 36)).cumsum(0), aspect="auto", cmap="viridis")
    cb = fig.colorbar(im, ax=ax)
    ax.set_xlabel("x")
    ax.set_ylabel("y")
    fig.tight_layout()
    return _raster(fig, [ax], [cb.ax])


def clutter(rng):
    """Long straight lines inside the plot: axhline/axvline, steps, bars, legend box."""
    fig = _fig(*_size(rng, (6, 7), (4, 5)), 100)
    ax = fig.add_subplot()
    x, y = _wiggle(rng, 30)
    ax.step(x, y, where="mid", label="step")
    ax.errorbar(x, y + 1.0, yerr=0.3, fmt="none", ecolor="C1", label="err")
    ax.bar(x[::3], -0.8, width=0.2, bottom=-1.5, color="C2", label="bar")
    ax.axhline(0.4, color="k", lw=1)
    ax.axvline(5.0, color="k", lw=1)
    ax.axhline(-1.5, color="0.5", lw=1, ls="--")
    ax.legend(loc="upper left", frameon=True, fontsize=14, ncols=2)
    ax.text(5.5, -1.2, "annotation\nbox", bbox=dict(boxstyle="square", fc="w", ec="k"), fontsize=14)
    _labels(ax, rng)
    fig.tight_layout()
    return _raster(fig, [ax])


def boxes(rng):
    """A graph plus framed text/table-like rectangles that are not graphs."""
    fig = _fig(8, 4.5, 100)
    ax = fig.add_axes([0.08, 0.14, 0.5, 0.76])
    ax.plot(*_wiggle(rng))
    for y0, h in ((0.62, 0.28), (0.14, 0.4)):
        fig.add_artist(Rectangle((0.64, y0), 0.32, h, transform=fig.transFigure, fill=False, ec="k", lw=1))
    fig.text(0.66, 0.8, "run summary\nmean 1.2\nstd 0.4", fontsize=12, va="top")
    for k in range(1, 4):                                       # table rows
        fig.add_artist(Rectangle((0.64, 0.14 + k * 0.1), 0.32, 0, transform=fig.transFigure, fill=False, ec="k", lw=0.8))
    return _raster(fig, [ax])


def dark(rng):
    with matplotlib.rc_context(matplotlib.style.library["dark_background"]):
        fig = _fig(*_size(rng), 100)
        ax = fig.add_subplot()
        ax.plot(*_wiggle(rng))
        _labels(ax, rng)
        fig.tight_layout()
        return _raster(fig, [ax])


def loglog(rng):
    fig = _fig(*_size(rng), 100)
    ax = fig.add_subplot()
    x = np.logspace(-2, 3, 60)
    ax.loglog(x, x ** rng.uniform(0.5, 1.5) * np.exp(0.1 * rng.normal(size=60)))
    _labels(ax, rng)
    fig.tight_layout()
    return _raster(fig, [ax])


def inset(rng):
    fig = _fig(*_size(rng, (6, 7), (4.5, 5.5)), 100)
    ax = fig.add_subplot()
    ax.plot(*_wiggle(rng, 200))
    ins = ax.inset_axes([0.55, 0.55, 0.38, 0.35])
    ins.plot(*_wiggle(rng, 40))
    _labels(ax, rng)
    fig.tight_layout()
    return _raster(fig, [ax, ins])


def twin(rng):
    fig = _fig(*_size(rng), 100)
    ax = fig.add_subplot()
    ax.plot(*_wiggle(rng))
    ax.twinx().plot(*_wiggle(rng), color="C1")
    _labels(ax, rng)
    fig.tight_layout()
    return _raster(fig, [ax])


def lowres(rng):
    fig = _fig(5, 3.5, 50)
    ax = fig.add_subplot()
    ax.plot(*_wiggle(rng))
    fig.tight_layout()
    return _raster(fig, [ax])


def hidpi(rng):
    fig = _fig(5, 3.5, 200)
    ax = fig.add_subplot()
    ax.plot(*_wiggle(rng), lw=3)
    for s in ax.spines.values():
        s.set_linewidth(2)
    ax.tick_params(width=2, length=8)
    _labels(ax, rng)
    fig.tight_layout()
    return _raster(fig, [ax])


def jpeg_noise(rng):
    rgb, gt, ign = single(rng)
    from PIL import Image
    buf = io.BytesIO()
    noisy = np.clip(rgb + rng.normal(0, 5, rgb.shape), 0, 255).astype(np.uint8)
    Image.fromarray(noisy).save(buf, "JPEG", quality=35)
    return np.asarray(Image.open(buf).convert("RGB")).copy(), gt, ign


SCENARIOS = {
    "single": single, "single-open": single_open, "inward": inward, "grid": grid,
    "subplots": subplots, "faint": faint, "touching": touching, "joint": joint, "imshow-cbar": imshow_cbar,
    "clutter": clutter, "boxes": boxes, "dark": dark, "loglog": loglog, "inset": inset,
    "twin": twin, "lowres": lowres, "hidpi": hidpi, "jpeg-noise": jpeg_noise,
}


def synthetic(names=None, repeats: int = 2, seed: int = 0) -> list[Case]:
    """The synthetic cases; *repeats* variants of each, `v0`, `v1`, ... differing in data and size."""
    cases = []
    for name in names or SCENARIOS:
        for k in range(repeats):
            rng = np.random.default_rng([seed, k, sum(map(ord, name))])
            rgb, gt, ign = SCENARIOS[name](rng)
            cases.append(Case(name, f"v{k}", rgb, gt, ign))
    return cases


# ── annotated real images ────────────────────────────────────────────────────

def real(paths) -> list[Case]:
    """Images (files, or folders of images) with optional annotations.

    Per image `NAME.json`: `{"graphs": [[l, t, r, b], ...], "ignore": [...]}` in
    pixel coordinates (pixel i spans [i, i+1), so juxt's scene coordinates fit
    after subtracting 0.5, done below for juxt graphs files).  Alternatively one
    `*.graphs.yaml` written by juxt's `:graph-save` for per-image graphs
    (`:graph-share off`); a set belongs to the image whose file name contains
    every value of the set's `coord`.  An image without annotation is still run
    through the algorithms, just not scored.
    """
    from PIL import Image

    paths = [Path(p) for p in ([paths] if isinstance(paths, (str, Path)) else paths)]
    exts = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp")
    images = []
    for p in paths:
        images += sorted(q for q in p.iterdir() if q.suffix.lower() in exts) if p.is_dir() else [p]
    folders = list(dict.fromkeys(p if p.is_dir() else p.parent for p in paths))
    juxt_sets = []
    for folder in folders:
        for f in sorted(folder.glob("*.graphs.yaml")) + sorted(folder.glob("*.graphs.yml")):
            import yaml
            juxt_sets += yaml.safe_load(f.read_text()).get("sets") or []

    cases = []
    for img in images:
        gt: list[RectT] = []
        ignore: list[RectT] = []
        sidecar = img.with_suffix(".json")
        if sidecar.exists():
            data = json.loads(sidecar.read_text())
            gt = [tuple(map(float, r)) for r in data.get("graphs", [])]
            ignore = [tuple(map(float, r)) for r in data.get("ignore", [])]
        for s in juxt_sets:
            coord = s.get("coord") or {}
            if coord and all(str(v) in img.stem for v in coord.values()):
                for g in s["graphs"]:
                    (x0, y0), (x1, y1) = g["p0"], g["p1"]
                    gt.append((min(x0, x1) - 0.5, min(y0, y1) - 0.5, max(x0, x1) - 0.5, max(y0, y1) - 0.5))
        im = Image.open(img).convert("RGBA")
        flat = Image.new("RGBA", im.size, "white")              # transparent pixels become white
        rgb = np.asarray(Image.alpha_composite(flat, im).convert("RGB")).copy()
        cases.append(Case("real", img.stem.replace("_", "-"), rgb, gt, ignore,
                          note="" if gt else "no annotation"))
    return cases
