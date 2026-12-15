"""Sharing an axis range between lined-up graphs (no Qt, no tesseract)."""
from juxt.graph_share import aligned, find_donor, same_ticks, share_axes
from juxt.graphs import Graph, GraphAxis


def graph(name, left, top, right, bottom, **axes):
    """A graph over the pixel box (the (0,0) corner is the bottom left)."""
    return Graph(name, (left, bottom), (right, top), **axes)


COLS = ([40, 100, 160, 220, 280], [60, 120, 180, 240])     # left-edge rows, bottom-edge columns (pixels)


def ticks_for(*graphs, rows=None, cols=None):
    return {g.name: (rows or COLS[0], cols or COLS[1]) for g in graphs}


class TestAligned:
    def test_same_columns(self):
        a, b = graph("A", 50, 10, 300, 150), graph("B", 52, 200, 299, 340)
        assert aligned(a, b, "x") and not aligned(a, b, "y")

    def test_different_widths(self):
        assert not aligned(graph("A", 50, 10, 300, 150), graph("B", 50, 200, 420, 340), "x")


class TestSameTicks:
    def test_equal_within_tolerance(self):
        assert same_ticks([60, 120, 180], [61, 119, 181], 250)

    def test_needs_two(self):
        assert not same_ticks([60], [60], 250) and not same_ticks([], [], 250)

    def test_different_count_or_place(self):
        assert not same_ticks([60, 120, 180], [60, 120], 250)
        assert not same_ticks([60, 120, 180], [60, 140, 180], 250)

    def test_order_does_not_matter(self):
        assert same_ticks([180, 60, 120], [60, 120, 180], 250)


class TestFindDonor:
    def test_the_graph_below_in_the_same_column(self):
        top = graph("A", 50, 10, 300, 150)
        low = graph("B", 50, 200, 300, 340, x=GraphAxis(0, 10))
        assert find_donor(top, "x", [top, low], ticks_for(top, low)) is low

    def test_a_graph_without_a_range_is_no_donor(self):
        top, low = graph("A", 50, 10, 300, 150), graph("B", 50, 200, 300, 340)
        assert find_donor(top, "x", [top, low], ticks_for(top, low)) is None

    def test_not_aligned_is_no_donor(self):
        top = graph("A", 50, 10, 300, 150)
        low = graph("B", 50, 200, 420, 340, x=GraphAxis(0, 10))
        assert find_donor(top, "x", [top, low], ticks_for(top, low)) is None

    def test_other_ticks_are_no_donor(self):
        top, low = graph("A", 50, 10, 300, 150), graph("B", 50, 200, 300, 340, x=GraphAxis(0, 10))
        ticks = {"A": COLS, "B": (COLS[0], [60, 100, 200, 240])}
        assert find_donor(top, "x", [top, low], ticks) is None

    def test_no_ticks_no_donor(self):
        top, low = graph("A", 50, 10, 300, 150), graph("B", 50, 200, 300, 340, x=GraphAxis(0, 10))
        assert find_donor(top, "x", [top, low], {"A": ([], []), "B": COLS}) is None

    def test_y_looks_along_the_row(self):
        left = graph("A", 50, 10, 300, 150, y=GraphAxis(100, 300))
        right = graph("B", 350, 10, 600, 150)
        assert find_donor(right, "y", [left, right], ticks_for(left, right)) is left
        assert find_donor(right, "x", [left, right], ticks_for(left, right)) is None


class TestShareAxes:
    def test_copies_the_whole_axis(self):
        top = graph("A", 50, 10, 300, 150)
        low = graph("B", 50, 200, 300, 340, x=GraphAxis(1, 1000, log=True))
        assert share_axes([(top, "x")], [top, low], ticks_for(top, low)) == [(top, "x", low)]
        assert top.x == GraphAxis(1, 1000, log=True) and top.x is not low.x

    def test_a_filled_graph_serves_the_next(self):
        a = graph("A", 50, 10, 300, 150)
        b = graph("B", 50, 200, 300, 340)
        c = graph("C", 50, 400, 300, 540, x=GraphAxis(0, 5))
        done = share_axes([(a, "x"), (b, "x")], [a, b, c], ticks_for(a, b, c))
        assert len(done) == 2 and a.x == b.x == c.x

    def test_an_axis_that_is_already_set_is_left_alone(self):
        a = graph("A", 50, 10, 300, 150, x=GraphAxis(7, 9))
        b = graph("B", 50, 200, 300, 340, x=GraphAxis(0, 10))
        assert share_axes([(a, "x")], [a, b], ticks_for(a, b)) == [] and a.x == GraphAxis(7, 9)

    def test_nothing_changes_without_a_match(self):
        a, b = graph("A", 50, 10, 300, 150), graph("B", 400, 200, 600, 340, x=GraphAxis(0, 10))
        assert share_axes([(a, "x")], [a, b], ticks_for(a, b)) == [] and not a.x.is_set
