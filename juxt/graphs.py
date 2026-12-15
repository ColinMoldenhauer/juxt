"""Read data values off a static plot.

A *graph* is a rectangle on an image whose two corners are known in graph
coordinates: the first click is (0, 0), the second (1, 1).  Giving the axis
ends data values (and optionally a log scale) turns a cursor position into
data coordinates.  Nothing here depends on Qt; positions are image pixels.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class GraphAxis:
    """One axis: the data values at graph coordinates 0 and 1."""

    lo: float = 0.0
    hi: float = 1.0
    log: bool = False

    def validate(self) -> None:
        if self.lo == self.hi:
            raise ValueError("axis ends must differ")
        if self.log and (self.lo <= 0 or self.hi <= 0):
            raise ValueError("a log axis needs positive ends")

    def to_data(self, f: float) -> float:
        """Data value at graph coordinate *f*."""
        if self.log:
            la, lb = math.log10(self.lo), math.log10(self.hi)
            return 10 ** (la + f * (lb - la))
        return self.lo + f * (self.hi - self.lo)

    def to_graph(self, v: float) -> float:
        """Graph coordinate of data value *v*."""
        if self.log:
            la, lb = math.log10(self.lo), math.log10(self.hi)
            return (math.log10(v) - la) / (lb - la)
        return (v - self.lo) / (self.hi - self.lo)


@dataclass
class Graph:
    """A plot area: image pixel points *p0* = (0, 0) and *p1* = (1, 1)."""

    name: str
    p0: tuple[float, float]
    p1: tuple[float, float]
    x: GraphAxis = field(default_factory=GraphAxis)
    y: GraphAxis = field(default_factory=GraphAxis)

    def __post_init__(self):
        if self.p0[0] == self.p1[0] or self.p0[1] == self.p1[1]:
            raise ValueError("the corners must differ in both directions")

    def frac(self, px: float, py: float) -> tuple[float, float]:
        """Graph coordinates of the image point (*px*, *py*)."""
        return ((px - self.p0[0]) / (self.p1[0] - self.p0[0]),
                (py - self.p0[1]) / (self.p1[1] - self.p0[1]))

    def data(self, px: float, py: float) -> tuple[float, float]:
        fx, fy = self.frac(px, py)
        return self.x.to_data(fx), self.y.to_data(fy)

    def pixel(self, vx: float, vy: float) -> tuple[float, float]:
        """Image point of the data value (*vx*, *vy*)."""
        fx, fy = self.x.to_graph(vx), self.y.to_graph(vy)
        return (self.p0[0] + fx * (self.p1[0] - self.p0[0]),
                self.p0[1] + fy * (self.p1[1] - self.p0[1]))

    def contains(self, px: float, py: float) -> bool:
        fx, fy = self.frac(px, py)
        return 0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0

    def rect(self) -> tuple[float, float, float, float]:
        """(left, top, right, bottom) in image pixels, whatever the click order."""
        return (min(self.p0[0], self.p1[0]), min(self.p0[1], self.p1[1]),
                max(self.p0[0], self.p1[0]), max(self.p0[1], self.p1[1]))

    @property
    def calibrated(self) -> bool:
        return self.x != GraphAxis() or self.y != GraphAxis()


class GraphSet:
    """The graphs of one image (or of one pattern), and which one is selected."""

    def __init__(self):
        self.graphs: list[Graph] = []
        self.selected: int = 0

    def __bool__(self) -> bool:
        return bool(self.graphs)

    def _next_name(self) -> str:
        taken = {g.name for g in self.graphs}
        n = 1
        while f"G{n}" in taken:
            n += 1
        return f"G{n}"

    def add(self, p0, p1) -> Graph:
        g = Graph(self._next_name(), tuple(p0), tuple(p1))
        self.graphs.append(g)
        self.selected = len(self.graphs) - 1
        return g

    def find(self, name: str) -> Graph | None:
        """The graph called *name* (case-blind), or the one at 1-based index."""
        for g in self.graphs:
            if g.name.lower() == name.lower():
                return g
        if name.isdigit() and 1 <= int(name) <= len(self.graphs):
            return self.graphs[int(name) - 1]
        return None

    def current(self) -> Graph | None:
        if not self.graphs:
            return None
        return self.graphs[min(self.selected, len(self.graphs) - 1)]

    def select(self, g: Graph) -> None:
        self.selected = self.graphs.index(g)

    def cycle(self, step: int = 1) -> Graph | None:
        if self.graphs:
            self.selected = (self.selected + step) % len(self.graphs)
        return self.current()

    def remove(self, g: Graph) -> None:
        i = self.graphs.index(g)
        del self.graphs[i]
        self.selected = max(0, min(self.selected, len(self.graphs) - 1))
        if i < self.selected:
            self.selected -= 1

    def hit(self, px: float, py: float) -> Graph | None:
        """The graph under the image point: one whose area holds it, the
        selected one first when several overlap; None when no area does."""
        cur = self.current()
        if cur is not None and cur.contains(px, py):
            return cur
        for g in self.graphs:
            if g.contains(px, py):
                return g
        return None

    def copy(self) -> "GraphSet":
        out = GraphSet()
        out.graphs = [Graph(g.name, g.p0, g.p1, GraphAxis(**vars(g.x)), GraphAxis(**vars(g.y)))
                      for g in self.graphs]
        out.selected = self.selected
        return out


class GraphStore:
    """Graph sets by scope.

    Shared (the default): one set per template label, so every image of a
    pattern reads against the same graph.  Unshared: one set per image
    position, for a pattern whose axes differ from plot to plot.
    """

    def __init__(self, shared: bool = True):
        self.shared = shared
        self._sets: dict[object, GraphSet] = {}

    def scope(self, label: str, key: tuple):
        return label if self.shared else (label, key)

    def get(self, label: str, key: tuple, create: bool = False) -> GraphSet | None:
        sc = self.scope(label, key)
        gs = self._sets.get(sc)
        if gs is None and create:
            gs = self._sets[sc] = GraphSet()
        return gs

    def set_shared(self, shared: bool, label: str, key: tuple) -> None:
        """Switch scope; the image on show keeps the graphs it had."""
        if shared == self.shared:
            return
        here = self.get(label, key)
        self.shared = shared
        target = self.scope(label, key)
        if here and (not shared or target not in self._sets):
            self._sets[target] = here.copy()

    def clear(self) -> None:
        self._sets.clear()


# ── Values ───────────────────────────────────────────────────────────────────

def fmt_value(v: float) -> str:
    """Compact number for a readout: 4 significant digits."""
    if v == 0:
        return "0"
    return f"{v:.4g}"


def apply_range(g: Graph, tokens: list[str]) -> None:
    """Set the axis ends and scales of *g* from command-style *tokens*.

    `XMIN XMAX YMIN YMAX [xlog] [ylog] [log] [lin]`: four numbers in that
    order, `xlog`/`ylog` (or `log` for both) for a log scale, `lin` for a
    linear one on both.  Fewer than four numbers is an error, none at all
    changes only the scales.  Nothing is changed when anything is invalid.
    """
    nums: list[float] = []
    xlog, ylog = g.x.log, g.y.log
    for t in tokens:
        t = t.lower()
        if t == "xlog":
            xlog = True
        elif t == "ylog":
            ylog = True
        elif t == "log":
            xlog = ylog = True
        elif t in ("lin", "linear"):
            xlog = ylog = False
        else:
            try:
                nums.append(float(t))
            except ValueError:
                raise ValueError(f"not a number or flag: {t!r}") from None
    if nums and len(nums) != 4:
        raise ValueError("expected XMIN XMAX YMIN YMAX")
    x = GraphAxis(*(nums[:2] or (g.x.lo, g.x.hi)), xlog)
    y = GraphAxis(*(nums[2:] or (g.y.lo, g.y.hi)), ylog)
    x.validate()
    y.validate()
    g.x, g.y = x, y
