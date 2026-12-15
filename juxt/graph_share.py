"""Give a graph the data range of another that shares its axis.

Subplots with a shared axis draw the tick labels once, on the outer plot; the
others keep their tick marks only, so there is nothing to read.  Such a graph is
recognised by its tick marks: when its plot area lines up with a graph whose axis
is known and the tick marks sit at the same pixels, the axis is the same.
Nothing here depends on Qt; *ticks* come from `graph_detect.tick_positions`.
"""
from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from .graphs import Graph, GraphAxis

AXES = ("x", "y")


def tolerance(span: float) -> float:
    """How far (pixels) edges and ticks may differ and still count as the same."""
    return 2.0 + 0.004 * span


def _extent(g: Graph, axis: str) -> tuple[float, float]:
    l, t, r, b = g.rect()
    return (l, r) if axis == "x" else (t, b)


def aligned(g: Graph, h: Graph, axis: str) -> bool:
    """Do the plot areas span the same pixels along *axis* (the same columns for x, rows for y)?"""
    (a0, a1), (b0, b1) = _extent(g, axis), _extent(h, axis)
    tol = tolerance(a1 - a0)
    return abs(a0 - b0) <= tol and abs(a1 - b1) <= tol


def same_ticks(a: Sequence[float], b: Sequence[float], span: float) -> bool:
    """Do two sets of tick positions (at least two) agree one by one?"""
    if len(a) < 2 or len(a) != len(b):
        return False
    tol = tolerance(span)
    return all(abs(p - q) <= tol for p, q in zip(sorted(a), sorted(b)))


def _ticks_of(ticks: Mapping[str, tuple[Sequence[float], Sequence[float]]], g: Graph, axis: str) -> Sequence[float]:
    rows, columns = ticks.get(g.name, ((), ()))
    return columns if axis == "x" else rows


def find_donor(g: Graph, axis: str, graphs: Collection[Graph],
               ticks: Mapping[str, tuple[Sequence[float], Sequence[float]]]) -> Graph | None:
    """A graph with data values on *axis*, lined up with *g* and with ticks at the same places.

    *ticks* maps a graph name to the tick positions on its left edge (rows) and
    bottom edge (columns), in pixels.
    """
    mine = _ticks_of(ticks, g, axis)
    lo, hi = _extent(g, axis)
    for h in graphs:
        if h is g or not getattr(h, axis).is_set or not aligned(g, h, axis):
            continue
        if same_ticks(mine, _ticks_of(ticks, h, axis), hi - lo):
            return h
    return None


def share_axes(wanted: Sequence[tuple[Graph, str]], graphs: Collection[Graph],
               ticks: Mapping[str, tuple[Sequence[float], Sequence[float]]]) -> list[tuple[Graph, str, Graph]]:
    """Fill the axes in *wanted* ((graph, "x" or "y") pairs) from lined-up graphs; what was filled.

    Passes repeat while something changes, so a graph filled from one neighbour
    can in turn serve another.  An axis nobody matches is left as it was.
    """
    done: list[tuple[Graph, str, Graph]] = []
    pending = [(g, a) for g, a in wanted if not getattr(g, a).is_set]
    while pending:
        progress = False
        for g, axis in list(pending):
            donor = find_donor(g, axis, graphs, ticks)
            if donor is None:
                continue
            d = getattr(donor, axis)
            setattr(g, axis, GraphAxis(d.lo, d.hi, d.log, d.time, True))
            done.append((g, axis, donor))
            pending.remove((g, axis))
            progress = True
        if not progress:
            break
    return done
