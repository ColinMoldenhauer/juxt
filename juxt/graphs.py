"""Read data values off a static plot.

A *graph* is a rectangle on an image whose two corners are known in graph
coordinates: the first click is (0, 0), the second (1, 1).  Giving the axis
ends data values (and optionally a log scale) turns a cursor position into
data coordinates.  Nothing here depends on Qt; positions are image pixels.
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path

from . import graph_time


@dataclass
class GraphAxis:
    """One axis: the data values at graph coordinates 0 and 1."""

    lo: float = 0.0
    hi: float = 1.0
    log: bool = False
    time: bool = False      # values are seconds since 1970-01-01 UTC, shown as dates
    known: bool = field(default=False, compare=False)   # a range was given, even if it is the default 0..1

    @property
    def is_set(self) -> bool:
        """Does the axis have data values (else it runs 0..1, the graph coordinates)?"""
        return self.known or self != GraphAxis()

    def validate(self) -> None:
        if self.lo == self.hi:
            raise ValueError("axis ends must differ")
        if self.log and (self.lo <= 0 or self.hi <= 0):
            raise ValueError("a log axis needs positive ends")
        if self.log and self.time:
            raise ValueError("a time axis cannot be logarithmic")

    def fmt(self, v: float) -> str:
        """*v* for a readout: a date on a time axis, else 4 significant digits."""
        return graph_time.fmt_time(v, self.hi - self.lo) if self.time else fmt_value(v)

    def copy_text(self, v: float) -> str:
        """*v* for the clipboard: ISO text on a time axis, else 6 significant digits."""
        return graph_time.iso(v) if self.time else f"{v:.6g}"

    def edit_text(self, v: float) -> str:
        """*v* as `apply_range` reads it back."""
        return graph_time.iso(v) if self.time else f"{v:g}"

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

    def value_text(self, vx: float, vy: float) -> str:
        """`X=..  Y=..` (`-` for an axis without data values), or the graph coordinates `x=..  y=..` when neither has any."""
        if not self.calibrated:
            return f"x={self.x.to_graph(vx):.3f}  y={self.y.to_graph(vy):.3f}"
        x = self.x.fmt(vx) if self.x.is_set else "-"
        y = self.y.fmt(vy) if self.y.is_set else "-"
        return f"X={x}  Y={y}"

    def readout_text(self, vx: float, vy: float) -> str:
        """The readout for the data point (*vx*, *vy*): name, data values, graph coordinates in brackets."""
        text = f"{self.name}  {self.value_text(vx, vy)}"
        if not self.calibrated:
            return text
        return f"{text}  (x={self.x.to_graph(vx):.3f}  y={self.y.to_graph(vy):.3f})"

    def copy_text(self, vx: float, vy: float) -> str:
        """The values for the clipboard, tab separated; empty for an axis without data values when the other has some."""
        x = self.x.copy_text(vx) if self.x.is_set or not self.calibrated else ""
        y = self.y.copy_text(vy) if self.y.is_set or not self.calibrated else ""
        return f"{x}\t{y}"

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
        return self.x.is_set or self.y.is_set

    def to_dict(self) -> dict:
        return {"name": self.name, "p0": list(self.p0), "p1": list(self.p1),
                "x": _axis_to_dict(self.x), "y": _axis_to_dict(self.y)}

    @classmethod
    def from_dict(cls, d: dict) -> "Graph":
        """Rebuild a graph; any malformed or invalid field is a ValueError."""
        try:
            g = cls(str(d["name"]), _point(d["p0"]), _point(d["p1"]),
                    _axis_from_dict(d.get("x")), _axis_from_dict(d.get("y")))
        except (KeyError, TypeError) as e:
            raise ValueError(f"malformed graph: {e!r}") from None
        g.x.validate()
        g.y.validate()
        return g


def _axis_to_dict(a: GraphAxis) -> dict:
    d = {"lo": a.lo, "hi": a.hi, "log": a.log}
    if a.time:
        d["time"] = True
    if a.known and a == GraphAxis():                       # only then the values cannot tell
        d["known"] = True
    return d


def _axis_from_dict(d: dict | None) -> GraphAxis:
    d = d or {}
    return GraphAxis(float(d.get("lo", 0.0)), float(d.get("hi", 1.0)), bool(d.get("log", False)),
                     bool(d.get("time", False)), bool(d.get("known", False)))


def _point(v) -> tuple[float, float]:
    x, y = v
    return float(x), float(y)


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

    def find(self, name: str, by_index: bool = True) -> Graph | None:
        """The graph called *name* (case-blind), or with *by_index* the one at
        that 1-based index."""
        for g in self.graphs:
            if g.name.lower() == name.lower():
                return g
        if by_index and name.isdigit() and 1 <= int(name) <= len(self.graphs):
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

    def clear(self) -> None:
        self.graphs.clear()
        self.selected = 0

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

    def items(self):
        """(label, image key or None when shared, set) for every non-empty set."""
        for sc, gs in self._sets.items():
            if gs:
                yield (sc, None, gs) if self.shared else (sc[0], sc[1], gs)

    def put(self, label: str, key: tuple, gs: GraphSet) -> None:
        self._sets[self.scope(label, key)] = gs


# ── Persistence ──────────────────────────────────────────────────────────────

_VERSION = 1


def pattern_id(parts: list[str]) -> str:
    """Short stable name for a pattern (its templates and host), for a file name."""
    return hashlib.sha1("\n".join(parts).encode()).hexdigest()[:16]


def store_to_dict(store: GraphStore, coord_of: Callable[[tuple], dict], pattern: str = "") -> dict:
    """The store as plain data; images are named by axis values, not indices."""
    sets = []
    for label, key, gs in store.items():
        d = {"label": label}
        if key is not None:
            d["coord"] = dict(coord_of(key))
        d["selected"] = gs.selected
        d["graphs"] = [g.to_dict() for g in gs.graphs]
        sets.append(d)
    return {"version": _VERSION, "pattern": pattern, "shared": store.shared, "sets": sets}


def store_from_dict(data: dict, key_of: Callable[[dict], tuple | None],
                    labels: Collection[str] | None = None) -> tuple[GraphStore, int]:
    """Rebuild a store; returns it and how many sets were skipped.

    A set is skipped when its template label is not in *labels* or *key_of*
    finds no image for its coordinates (the axes have changed since).  A
    malformed file is a ValueError.
    """
    if not isinstance(data, dict) or data.get("version") != _VERSION:
        raise ValueError("not a juxt graphs file")
    store = GraphStore(bool(data.get("shared", True)))
    skipped = 0
    for d in data.get("sets") or []:
        try:
            label = str(d.get("label", ""))
            graphs = [Graph.from_dict(g) for g in d["graphs"]]
            selected = int(d.get("selected", 0))
            coord = d.get("coord")
        except (KeyError, TypeError, AttributeError) as e:
            raise ValueError(f"malformed set: {e!r}") from None
        key = key_of(coord) if not store.shared else ()
        if (labels is not None and label not in labels) or key is None or not graphs:
            skipped += 1
            continue
        gs = GraphSet()
        gs.graphs = graphs
        gs.selected = max(0, min(selected, len(graphs) - 1))
        store.put(label, key, gs)
    return store, skipped


def write_file(path: str | Path, data: dict) -> None:
    import yaml

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, sort_keys=False, default_flow_style=None)
    tmp.replace(path)


def read_file(path: str | Path) -> dict:
    import yaml

    with open(path, encoding="utf-8") as f:
        try:
            return yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ValueError(f"not valid YAML: {e}") from None


# ── Values ───────────────────────────────────────────────────────────────────

def fmt_value(v: float) -> str:
    """Compact number for a readout: 4 significant digits."""
    if v == 0:
        return "0"
    return f"{v:.4g}"


RANGE_FLAGS = ("xlog", "ylog", "log", "lin", "linear", "xtime", "ytime")


def is_range_token(t: str) -> bool:
    """Is *t* a number, date or flag of `apply_range` (as opposed to a graph name)?"""
    if t.lower() in RANGE_FLAGS or graph_time.is_date_token(t):
        return True
    try:
        float(t)
    except ValueError:
        return False
    return True


def apply_range(g: Graph, tokens: list[str]) -> None:
    """Set the axis ends and scales of *g* from command-style *tokens*.

    `XMIN XMAX YMIN YMAX [xlog] [ylog] [log] [lin] [xtime] [ytime]`: four
    values in that order, `xlog`/`ylog` (or `log` for both) for a log scale,
    `lin` for a linear one on both.  A value written as a date (`2020-03-01`,
    `Jan 2020`) makes its axis a time axis, as does `xtime`/`ytime` (then a bare
    `2020` is the start of that year).  Fewer than four values is an error, none
    at all changes only the scales.  Nothing is changed when anything is invalid.
    """
    vals: list[str] = []
    xlog, ylog = g.x.log, g.y.log
    xtime = ytime = None
    for t in tokens:
        low = t.lower()
        if low == "xlog":
            xlog = True
        elif low == "ylog":
            ylog = True
        elif low == "log":
            xlog = ylog = True
        elif low in ("lin", "linear"):
            xlog = ylog = False
        elif low == "xtime":
            xtime = True
        elif low == "ytime":
            ytime = True
        else:
            vals.append(t)
    if vals and len(vals) != 4:
        raise ValueError("expected XMIN XMAX YMIN YMAX")

    def axis(old: GraphAxis, pair: list[str], log: bool, time: bool | None) -> GraphAxis:
        if not pair:
            return GraphAxis(old.lo, old.hi, log, bool(old.time if time is None else time), old.known)
        dated = [graph_time.is_date_token(v) for v in pair]
        if time is None:
            time = any(dated)
        if not time:
            try:
                return GraphAxis(float(pair[0]), float(pair[1]), log, False, True)
            except ValueError:
                raise ValueError(f"not a number or flag: {pair[0]!r} {pair[1]!r}") from None
        ends = []
        for v in pair:
            c = graph_time.parse_datetime(v)
            if not c:
                raise ValueError(f"not a date: {v!r}")
            ends.append(c[0])
        return GraphAxis(ends[0], ends[1], log, True, True)

    x = axis(g.x, vals[:2], xlog, xtime)
    y = axis(g.y, vals[2:], ylog, ytime)
    x.validate()
    y.validate()
    g.x, g.y = x, y
