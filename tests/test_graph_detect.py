"""Graph detection (juxt.graph_detect): pure bytes in, rectangles out."""
import pytest

from juxt.graph_detect import Params, detect_graphs


class Canvas:
    """A grey image to draw plot furniture on."""

    def __init__(self, w=400, h=300, bg=252):
        self.w, self.h = w, h
        self.px = bytearray([bg]) * (w * h)

    def hline(self, y, x0, x1, val=40, thick=2):
        for dy in range(thick):
            for x in range(x0, x1 + 1):
                self.px[(y + dy) * self.w + x] = val

    def vline(self, x, y0, y1, val=40, thick=2):
        for dx in range(thick):
            for y in range(y0, y1 + 1):
                self.px[y * self.w + x + dx] = val

    def plot(self, l, t, r, b, val=40, ticks=True, box=False, left_corner_tick=False):
        """Axis lines (an L, or a box) with outward ticks every 40 px."""
        self.hline(b, l, r, val)
        self.vline(l, t, b, val)
        if box:
            self.hline(t, l, r, val)
            self.vline(r, t, b, val)
        if ticks:
            for x in range(l + 40, r, 40):
                self.vline(x, b + 2, b + 6, val)
            for y in range(b - 40, t, -40):
                self.hline(y, l - 6, l - 2, val)
        if left_corner_tick:
            self.hline(b, l - 6, l - 1, val)                       # touches the spine, so the line runs on
        return self

    def detect(self, **kw):
        return detect_graphs(bytes(self.px), self.w, self.h, Params(**kw) if kw else None)


def _close(rect, l, t, r, b, tol=2):
    return rect.edges() == pytest.approx((l, t, r, b), abs=tol)


class TestDetectGraphs:
    def test_a_plot_with_ticks(self):
        found = Canvas().plot(50, 30, 350, 250, box=True).detect()
        assert len(found) == 1 and _close(found[0], 50.5, 30.5, 350.5, 250.5)
        assert max(found[0].ticks) >= 3

    def test_open_spines_give_the_same_graph(self):
        found = Canvas().plot(50, 30, 350, 250).detect()
        assert len(found) == 1 and _close(found[0], 50.5, 30.5, 350.5, 250.5)

    def test_faint_spines_need_the_fainter_levels(self):
        c = Canvas(bg=252).plot(50, 30, 350, 250, val=204)      # contrast 0.19
        assert len(c.detect()) == 1
        assert c.detect(levels=(0.3,)) == []

    def test_light_lines_on_a_dark_background(self):
        found = Canvas(bg=20).plot(50, 30, 350, 250, val=230).detect()
        assert len(found) == 1 and _close(found[0], 50.5, 30.5, 350.5, 250.5)

    def test_stacked_panels_come_in_reading_order(self):
        c = Canvas(400, 400).plot(50, 20, 350, 170).plot(50, 220, 350, 370)
        found = c.detect()
        assert [r.t for r in found] == pytest.approx([20.5, 220.5], abs=1.5)

    def test_side_by_side_panels_come_left_to_right(self):
        c = Canvas(500, 250).plot(30, 20, 230, 200).plot(280, 20, 480, 200)
        found = c.detect()
        assert [r.l for r in found] == pytest.approx([30.5, 280.5], abs=1.5)

    def test_a_frame_without_ticks_is_no_plot(self):
        c = Canvas().plot(50, 30, 350, 250)
        c.plot(120, 100, 260, 190, ticks=False, box=True)       # a text box inside
        found = c.detect()
        assert len(found) == 1 and _close(found[0], 50.5, 30.5, 350.5, 250.5)
        assert len(c.detect(min_ticks=0)) >= 2

    def test_a_tick_at_the_corner_does_not_hide_the_graph(self):
        found = Canvas().plot(50, 30, 350, 250, left_corner_tick=True).detect()
        assert len(found) == 1 and _close(found[0], 50.5, 30.5, 350.5, 250.5)

    def test_small_rectangles_are_dropped(self):
        c = Canvas(600, 450).plot(40, 40, 120, 110)             # 80x70 in 600x450
        assert c.detect(min_ticks=0) == []                      # too small, whatever its ticks
        assert len(c.detect(min_ticks=0, min_frac=0)) == 1

    def test_blank_and_tiny_images(self):
        assert Canvas().detect() == []
        assert detect_graphs(b"", 0, 0) == []
        assert detect_graphs(bytes(16), 4, 4) == []
        assert detect_graphs(bytes(10), 100, 100) == []         # fewer bytes than w * h

    def test_a_filled_image_is_no_plot(self):
        c = Canvas()
        for y in range(40, 240):
            c.hline(y, 60, 340, val=90, thick=1)                # a dark block, no axis lines
        assert c.detect() == []
