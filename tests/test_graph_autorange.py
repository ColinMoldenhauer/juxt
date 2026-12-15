""":graph-autorange: fill a graph's data range from the numbers at its ticks.

The reading tests run the real `tesseract` and are skipped where it is not
installed.  CI installs it on every platform and sets JUXT_REQUIRE_TESSERACT, so
there a missing or broken install fails the run instead of skipping.  The tests
that need *no* tesseract change PATH to find none (or only a stand-in), so both
cases run in the same session on every platform.
"""
from __future__ import annotations

import math
import os
import subprocess

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontInfo, QPainter, QPen, QPixmap

from juxt.graph_ocr import find_tesseract
from juxt.graphs import GraphAxis
from juxt.viewer import _COMMAND_HELP, _COMMANDS, ImageView
from test_graph_ocr import HEADER, fake_tesseract

REQUIRED = bool(os.environ.get("JUXT_REQUIRE_TESSERACT"))
BOX = (110, 40, 860, 480)                      # left, top, right, bottom of the plot area


@pytest.fixture
def real_tesseract():
    """Skip without tesseract, except where it is required (CI)."""
    if find_tesseract() is None:
        if REQUIRED:
            pytest.fail("JUXT_REQUIRE_TESSERACT is set but tesseract is not on PATH")
        pytest.skip("tesseract is not installed")


FONT_FILES = (                                   # for platforms where Qt's offscreen plugin finds no font
    os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "arial.ttf"),
    os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "segoeui.ttf"),
    "/System/Library/Fonts/Helvetica.ttc",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
)


def label_font() -> QFont:
    """An 18 px font that really draws; a system font file is loaded if Qt has none."""
    font = QFont()
    font.setPixelSize(18)
    if QFontInfo(font).family() and QFontInfo(font).pixelSize() > 0:
        return font
    for path in FONT_FILES:
        if os.path.exists(path):
            families = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(path))
            if families:
                font = QFont(families[0])
                font.setPixelSize(18)
                return font
    pytest.skip("no font available to draw the tick labels")


def render_plot(xticks, yticks, xlog=False, ylog=False, size=(900, 560), box=BOX, xrot=0, yrot=0):
    """A plot area with ticks and labels; *xticks* is [(value, label)], ends included.

    *xrot* / *yrot* turn the labels counterclockwise by that many degrees (matplotlib's `rotation`),
    anchored by the end of the text at its tick.
    """
    l, t, r, b = box
    pm = QPixmap(*size)
    pm.fill(QColor(255, 255, 255))
    p = QPainter(pm)
    p.setFont(label_font())
    p.setPen(QPen(QColor(0, 0, 0), 2))
    p.drawLine(l, t, l, b)
    p.drawLine(l, b, r, b)

    def frac(v, ticks, log):
        vals = [x for x, _ in ticks]
        lo, hi = min(vals), max(vals)
        return (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) if log \
            else (v - lo) / (hi - lo)

    for v, text in xticks:
        x = l + frac(v, xticks, xlog) * (r - l)
        p.drawLine(int(x), b + 2, int(x), b + 8)
        if xrot:
            p.save()
            p.translate(x, b + 12)
            p.rotate(-xrot)
            p.drawText(QRectF(-160, -12, 160, 24), Qt.AlignRight | Qt.AlignVCenter, text)
            p.restore()
        else:
            p.drawText(QRectF(x - 60, b + 10, 120, 24), Qt.AlignHCenter | Qt.AlignTop, text)
    for v, text in yticks:
        y = b - frac(v, yticks, ylog) * (b - t)
        p.drawLine(l - 8, int(y), l - 2, int(y))
        if yrot:
            p.save()
            p.translate(l - 12, y)
            p.rotate(-yrot)
            p.drawText(QRectF(-50, -26, 100, 26), Qt.AlignHCenter | Qt.AlignBottom, text)
            p.restore()
        else:
            p.drawText(QRectF(l - 90, y - 12, 78, 24), Qt.AlignRight | Qt.AlignVCenter, text)
    p.end()
    return pm


def ticks(*values):
    return [(v, f"{v:g}") for v in values]


@pytest.fixture
def make_view(viewer_config, qtbot):
    def make(pm, box=BOX):
        v = ImageView(viewer_config, {(i, j): pm for i in range(2) for j in range(2)})
        qtbot.addWidget(v)
        v.resize(1000, 700)
        v.show()
        l, t, r, b = box
        v._graph_set(create=True).add((l + 0.5, b + 0.5), (r + 0.5, t + 0.5))   # (0,0) bottom left
        return v
    return make


def axes_of(v):
    g = v._graph_set().current()
    return (g.x.lo, g.x.hi, g.x.log, g.x.time), (g.y.lo, g.y.hi, g.y.log, g.y.time)


def assert_axes(v, x, y, rel=0.02):
    """The ends of both axes, to *rel* of the span; log axes compare in decades.  None skips an axis."""
    for got, want, name in zip(axes_of(v), (x, y), "xy"):
        if want is None:
            continue
        (lo, hi, log, time), (wlo, whi, wlog, *wtime) = got, want
        assert log == wlog, f"{name}: log flag"
        assert time == (wtime[0] if wtime else False), f"{name}: time flag ({v._flash_msg})"
        f = math.log10 if log else float
        span = f(whi) - f(wlo)
        assert f(lo) == pytest.approx(f(wlo), abs=rel * span), f"{name} lo: {lo} ({v._flash_msg})"
        assert f(hi) == pytest.approx(f(whi), abs=rel * span), f"{name} hi: {hi} ({v._flash_msg})"


def assert_correct_or_untouched(v, x, y):
    """x is read right, or left as it was with a message that says so; y must be right.

    For labels turned by 45 degrees: how well tesseract reads them depends on its version and on
    how the text was drawn, so only the safe outcomes are demanded.
    """
    if axes_of(v)[0] == (0.0, 1.0, False, False):
        assert "x: no usable labels" in v._flash_msg, v._flash_msg
        assert_axes(v, None, y)
    else:
        assert_axes(v, x, y)


def test_the_command_is_registered():
    assert "graph-autorange" in _COMMANDS and "graph-autorange" in _COMMAND_HELP


def test_ci_has_tesseract():
    """Where tesseract is required, it must run and say its version."""
    if not REQUIRED:
        pytest.skip("only checked where JUXT_REQUIRE_TESSERACT is set (CI)")
    exe = find_tesseract()
    assert exe is not None, "tesseract is not on PATH"
    out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0 and "tesseract" in (out.stdout + out.stderr).lower()


class TestWithoutTesseract:
    """PATH holds no tesseract (or only a stand-in): the command says so and changes nothing."""

    @pytest.fixture
    def view(self, make_view):
        return make_view(render_plot(ticks(0, 5, 10), ticks(100, 200, 300)))

    def test_not_found_on_path(self, view, tmp_path, monkeypatch):
        (tmp_path / "empty").mkdir()
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
        assert find_tesseract() is None
        before = axes_of(view)
        view._cmd_execute("graph-autorange")
        assert "tesseract not found" in view._flash_msg
        assert axes_of(view) == before

    def test_a_failing_program_is_reported(self, view, tmp_path, monkeypatch):
        fake_tesseract(tmp_path / "bin", code=2)
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))
        before = axes_of(view)
        view._cmd_execute("graph-autorange")
        assert "tesseract failed" in view._flash_msg
        assert axes_of(view) == before

    def test_an_answer_without_numbers_changes_nothing(self, view, tmp_path, monkeypatch):
        fake_tesseract(tmp_path / "bin", HEADER)
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))
        before = axes_of(view)
        view._cmd_execute("graph-autorange")
        assert "no usable labels" in view._flash_msg
        assert axes_of(view) == before

    def test_detect_still_adds_the_graphs(self, viewer_config, qtbot, tmp_path, monkeypatch):
        (tmp_path / "empty").mkdir()
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
        v = ImageView(viewer_config, {(0, 0): render_plot(ticks(0, 5, 10), ticks(100, 200, 300))})
        qtbot.addWidget(v)
        v.resize(1000, 700)
        v.show()
        v._cmd_execute("graph-detect")
        v._graph_accept_candidates()
        g = v._graph_set().current()
        assert g.name == "G1" and not g.calibrated
        assert "added G1" in v._flash_msg and ":graph-autorange" in v._flash_msg

    def test_all_without_tesseract(self, view, tmp_path, monkeypatch):
        (tmp_path / "empty").mkdir()
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
        view._cmd_execute("graph-autorange all")
        assert "tesseract not found" in view._flash_msg

    def test_what_the_typed_command_acts_on(self, view):
        """Bare, `all` and a kind act on every graph (no single graph is highlighted); a name picks one."""
        view._graph_set().add((20.5, 30.5), (60.5, 10.5))
        for query, want in (("", None), ("all", None), ("time", None), ("G1", "G1"), ("2", "G2")):
            view._cmd = {"phase": "arg", "verb": "graph-autorange", "query": query}
            got = view._graph_cmd_target()
            assert (got.name if got else None) == want, query
        view._cmd = None

    def test_an_unknown_graph_is_named(self, view):
        view._cmd_execute("graph-autorange G9")
        assert "unknown graph" in view._flash_msg and "G1" in view._flash_msg

    def test_without_a_graph_there_is_nothing_to_do(self, viewer_config, qtbot):
        v = ImageView(viewer_config, {(0, 0): render_plot(ticks(0, 5, 10), ticks(1, 2, 3))})
        qtbot.addWidget(v)
        v._cmd_execute("graph-autorange")
        assert "no graph" in v._flash_msg


@pytest.mark.usefixtures("real_tesseract")
class TestWithTesseract:
    def test_linear_axes(self, make_view):
        v = make_view(render_plot(ticks(0, 2, 4, 6, 8, 10), ticks(100, 150, 200, 250, 300)))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (0, 10, False), (100, 300, False))
        assert "6/6 labels" in v._flash_msg and "5/5 labels" in v._flash_msg

    def test_a_log_axis_is_recognised(self, make_view):
        v = make_view(render_plot(ticks(0, 10, 20, 30, 40), ticks(1, 10, 100, 1000), ylog=True))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (0, 40, False), (1, 1000, True))

    def test_negative_values(self, make_view):
        v = make_view(render_plot(ticks(-10, -5, 0, 5, 10), ticks(0, 0.5, 1, 1.5)))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (-10, 10, False), (0, 1.5, False))

    def test_the_readout_gives_the_label_values(self, make_view):
        """End to end: the pixel of a tick reads as the value printed there."""
        v = make_view(render_plot(ticks(0, 2, 4, 6, 8, 10), ticks(100, 150, 200, 250, 300)))
        v._cmd_execute("graph-autorange")
        l, t, r, b = BOX
        x, y = v._graph_set().current().data(l + 0.6 * (r - l) + 0.5, b - 0.5 * (b - t) + 0.5)
        assert x == pytest.approx(6, abs=0.15) and y == pytest.approx(200, abs=3)

    def test_the_named_graph_is_read(self, make_view):
        v = make_view(render_plot(ticks(0, 5, 10), ticks(100, 200, 300)))
        gs = v._graph_set()
        gs.add((20.5, 30.5), (60.5, 10.5))                 # a second, tiny graph over nothing
        v._cmd_execute("graph-autorange G1")
        assert gs.find("G1").x.hi == pytest.approx(10, abs=0.2)
        assert not gs.find("G2").calibrated

    def test_a_plot_without_numbers_changes_nothing(self, make_view):
        pm = QPixmap(900, 560)
        pm.fill(QColor(255, 255, 255))
        p = QPainter(pm)
        p.setPen(QPen(QColor(0, 0, 0), 2))
        p.drawLine(110, 40, 110, 480)
        p.drawLine(110, 480, 860, 480)
        p.end()
        v = make_view(pm)
        before = axes_of(v)
        v._cmd_execute("graph-autorange")
        assert "no usable labels" in v._flash_msg and axes_of(v) == before

    def test_path_decides_whether_it_reads(self, make_view, tmp_path, monkeypatch):
        """The same view, with tesseract on PATH and then without."""
        v = make_view(render_plot(ticks(0, 2, 4, 6, 8, 10), ticks(100, 150, 200, 250, 300)))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (0, 10, False), (100, 300, False))
        g = v._graph_set().current()
        g.x, g.y = GraphAxis(), GraphAxis()                          # back to uncalibrated
        (tmp_path / "empty").mkdir()
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
        v._cmd_execute("graph-autorange")
        assert "tesseract not found" in v._flash_msg and not g.calibrated
        monkeypatch.undo()                                          # PATH is back
        v._cmd_execute("graph-autorange")
        assert_axes(v, (0, 10, False), (100, 300, False))


@pytest.mark.usefixtures("real_tesseract")
class TestRotatedLabels:
    X = ticks(0, 2, 4, 6, 8, 10)
    Y = ticks(100, 150, 200, 250, 300)
    XYEARS = [(v, f"{v}") for v in (2010, 2012, 2014, 2016, 2018, 2020)]

    def test_x_labels_turned_by_90_degrees(self, make_view):
        v = make_view(render_plot(self.X, self.Y, xrot=90))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (0, 10, False), (100, 300, False))

    def test_x_labels_turned_by_45_degrees_are_read_or_left_alone(self, make_view):
        v = make_view(render_plot(self.X, self.Y, xrot=45))
        v._cmd_execute("graph-autorange")
        assert_correct_or_untouched(v, (0, 10, False), (100, 300, False))

    def test_rotated_y_labels(self, make_view):
        v = make_view(render_plot(self.X, self.Y, yrot=90))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (0, 10, False), (100, 300, False))

    def test_both_axes_rotated(self, make_view):
        v = make_view(render_plot(self.X, self.Y, xrot=90, yrot=90))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (0, 10, False), (100, 300, False))

    def test_rotated_log_labels(self, make_view):
        v = make_view(render_plot(self.X, ticks(1, 10, 100, 1000), ylog=True, xrot=90))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (0, 10, False), (1, 1000, True))


def day(y, m, d):
    from juxt import graph_time
    return graph_time.parse_datetime(f"{y}-{m:02d}-{d:02d}")[0]


@pytest.mark.usefixtures("real_tesseract")
class TestDateLabels:
    YEARS = [(day(y, 1, 1), str(y)) for y in (2014, 2016, 2018, 2020, 2022)]
    Y = ticks(100, 150, 200, 250, 300)

    def test_years_along_x_are_a_time_axis(self, make_view):
        v = make_view(render_plot(self.YEARS, self.Y))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (day(2014, 1, 1), day(2022, 1, 1), False, True), (100, 300, False))

    def test_numeric_keeps_years_as_numbers(self, make_view):
        v = make_view(render_plot(self.YEARS, self.Y))
        v._cmd_execute("graph-autorange numeric")
        assert_axes(v, (2014, 2022, False), (100, 300, False))

    def test_iso_months(self, make_view):
        labels = [(day(2020, m, 1), f"2020-{m:02d}") for m in (1, 3, 5, 7, 9)]
        v = make_view(render_plot(labels, self.Y))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (day(2020, 1, 1), day(2020, 9, 1), False, True), (100, 300, False))

    def test_iso_days(self, make_view):
        labels = [(day(2020, 3, d), f"2020-03-{d:02d}") for d in (1, 8, 15, 22)]
        v = make_view(render_plot(labels, self.Y))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (day(2020, 3, 1), day(2020, 3, 22), False, True), (100, 300, False))

    def test_month_names_with_years(self, make_view):
        labels = [(day(2020, m, 1), f"{n} 2020") for m, n in ((1, "Jan"), (4, "Apr"), (7, "Jul"), (10, "Oct"))]
        v = make_view(render_plot(labels, self.Y))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (day(2020, 1, 1), day(2020, 10, 1), False, True), (100, 300, False))

    # Turned date strings are often read in fragments ("01", "03", ...), and fragments that are evenly
    # spaced numbers fit a numeric axis.  `time` asks for dates only, which fragments cannot be.
    @pytest.mark.parametrize("angle", [90, 45])
    def test_turned_date_labels_are_read_as_dates_or_left_alone(self, make_view, angle):
        labels = [(day(2020, m, 1), f"2020-{m:02d}-01") for m in (1, 3, 5, 7, 9)]
        v = make_view(render_plot(labels, self.Y, xrot=angle))
        v._cmd_execute("graph-autorange time")
        assert_correct_or_untouched(v, (day(2020, 1, 1), day(2020, 9, 1), False, True), (None))

    def test_the_readout_shows_dates(self, make_view):
        v = make_view(render_plot(self.YEARS, self.Y))
        v._cmd_execute("graph-autorange")
        g = v._graph_set().current()
        l, t, r, b = BOX
        vx, vy = g.data(l + 0.5 * (r - l) + 0.5, b - 0.5 * (b - t) + 0.5)
        assert g.x.fmt(vx).startswith("2018-0") and g.x.copy_text(vx).startswith("2018-")

    def test_a_date_axis_is_kept_through_the_range_form_text(self, make_view):
        v = make_view(render_plot(self.YEARS, self.Y))
        v._cmd_execute("graph-autorange")
        g = v._graph_set().current()
        from juxt.graphs import apply_range
        before = (g.x.lo, g.x.hi)
        apply_range(g, ["lin", g.x.edit_text(g.x.lo), g.x.edit_text(g.x.hi), g.y.edit_text(g.y.lo), g.y.edit_text(g.y.hi)])
        assert g.x.time and (g.x.lo, g.x.hi) == pytest.approx(before, abs=1.0)


def two_plots():
    """Two stacked plots with different ranges, and the boxes of their plot areas."""
    top = render_plot(ticks(0, 2, 4, 6, 8, 10), ticks(100, 150, 200, 250, 300))
    bottom = render_plot(ticks(0, 5, 10, 15, 20), ticks(1, 10, 100, 1000), ylog=True)
    pm = QPixmap(900, 1120)
    pm.fill(QColor(255, 255, 255))
    p = QPainter(pm)
    p.drawPixmap(0, 0, top)
    p.drawPixmap(0, 560, bottom)
    p.end()
    l, t, r, b = BOX
    return pm, BOX, (l, t + 560, r, b + 560)


@pytest.mark.usefixtures("real_tesseract")
class TestAllGraphs:
    @pytest.mark.parametrize("command", ["graph-autorange", "graph-autorange all"])
    def test_every_graph_is_read_by_default(self, make_view, command):
        pm, upper, lower = two_plots()
        v = make_view(pm, upper)
        gs = v._graph_set()
        gs.add((lower[0] + 0.5, lower[3] + 0.5), (lower[2] + 0.5, lower[1] + 0.5))
        v._cmd_execute(command)
        for g, want in ((gs.find("G1"), ((0, 10, False), (100, 300, False))),
                        (gs.find("G2"), ((0, 20, False), (1, 1000, True)))):
            for axis, (lo, hi, log) in zip((g.x, g.y), want):
                f = math.log10 if log else float
                span = f(hi) - f(lo)
                assert axis.log == log
                assert f(axis.lo) == pytest.approx(f(lo), abs=0.02 * span) and f(axis.hi) == pytest.approx(f(hi), abs=0.02 * span)
        assert "G1:" in v._flash_msg and "G2:" in v._flash_msg

    def test_a_name_reads_only_that_graph(self, make_view):
        pm, upper, lower = two_plots()
        v = make_view(pm, upper)
        gs = v._graph_set()
        gs.add((lower[0] + 0.5, lower[3] + 0.5), (lower[2] + 0.5, lower[1] + 0.5))     # G2 is selected
        v._cmd_execute("graph-autorange G1")
        assert gs.find("G1").calibrated and not gs.find("G2").calibrated
        v._cmd_execute("graph-autorange 2")                                            # an index works too
        assert gs.find("G2").calibrated

    def test_a_kind_alone_still_reads_every_graph(self, make_view):
        pm, upper, lower = two_plots()
        v = make_view(pm, upper)
        gs = v._graph_set()
        gs.add((lower[0] + 0.5, lower[3] + 0.5), (lower[2] + 0.5, lower[1] + 0.5))
        v._cmd_execute("graph-autorange numeric")
        assert all(g.calibrated for g in gs.graphs)

    def test_a_kind_and_a_graph_together(self, make_view):
        pm, upper, lower = two_plots()
        v = make_view(pm, upper)
        v._cmd_execute("graph-autorange G1 numeric")
        assert v._graph_set().find("G1").calibrated


@pytest.mark.usefixtures("real_tesseract")
class TestDetectReadsTheRange:
    @pytest.fixture
    def view(self, viewer_config, qtbot):
        pm, _, _ = two_plots()
        v = ImageView(viewer_config, {(0, 0): pm})
        qtbot.addWidget(v)
        v.resize(1000, 700)
        v.show()
        return v

    def test_accepting_the_candidates_reads_their_ranges(self, view):
        view._cmd_execute("graph-detect")
        view._graph_accept_candidates()
        gs = view._graph_set()
        assert [g.name for g in gs.graphs] == ["G1", "G2"]
        assert gs.find("G1").x.hi == pytest.approx(10, abs=0.3) and gs.find("G1").y.hi == pytest.approx(300, abs=6)
        assert gs.find("G2").y.log and gs.find("G2").x.hi == pytest.approx(20, abs=0.5)
        assert "G1:" in view._flash_msg and "G2:" in view._flash_msg

    def test_no_ocr_adds_them_unread(self, view):
        view._cmd_execute("graph-detect no-ocr")
        view._graph_accept_candidates()
        gs = view._graph_set()
        assert len(gs.graphs) == 2 and not any(g.calibrated for g in gs.graphs)
        assert ":graph-range" in view._flash_msg

    def test_the_choice_is_per_detect(self, view):
        view._cmd_execute("graph-detect no-ocr")
        view._cmd_execute("graph-detect")                      # asks again, now with reading
        view._graph_accept_candidates()
        assert all(g.calibrated for g in view._graph_set().graphs)


COLS = ((110, 500), (590, 980))                # left, right of the plot areas
ROWS = ((40, 330), (370, 660))                 # top, bottom (a 40 px gap: the labels below the top row would sit in it)
XTICKS = (ticks(0, 5, 10, 15, 20), ticks(100, 150, 200))
YTICKS = (ticks(0, 1, 2, 3), ticks(10, 20, 30))


def render_panels(xlabels=(False, True), ylabels=(True, False), xticks=XTICKS, yticks=YTICKS, size=(1040, 720),
                  top_xticks=None):
    """A 2x2 grid of plot areas with shared axes: x per column, y per row.

    The tick marks are drawn everywhere; the numbers only on the columns in *ylabels* (y) and
    the rows in *xlabels* (x), as matplotlib does with `sharex` and `sharey`.  *top_xticks*
    (one set per column) replaces the x ticks of the top row.
    Returns the pixmap and the plot areas (left, top, right, bottom), row by row.
    """
    pm = QPixmap(*size)
    pm.fill(QColor(255, 255, 255))
    p = QPainter(pm)
    p.setFont(label_font())
    p.setPen(QPen(QColor(0, 0, 0), 2))
    boxes = []
    for i, (t, b) in enumerate(ROWS):
        for j, (l, r) in enumerate(COLS):
            boxes.append((l, t, r, b))
            p.drawLine(l, t, l, b)
            p.drawLine(l, b, r, b)
            xs, ys = (top_xticks if top_xticks and i == 0 else xticks)[j], yticks[i]
            xv, yv = [v for v, _ in xs], [v for v, _ in ys]
            for v, text in xs:
                x = l + (v - min(xv)) / (max(xv) - min(xv)) * (r - l)
                p.drawLine(int(x), b + 2, int(x), b + 8)
                if xlabels[i]:
                    p.drawText(QRectF(x - 60, b + 10, 120, 24), Qt.AlignHCenter | Qt.AlignTop, text)
            for v, text in ys:
                y = b - (v - min(yv)) / (max(yv) - min(yv)) * (b - t)
                p.drawLine(l - 8, int(y), l - 2, int(y))
                if ylabels[j]:
                    p.drawText(QRectF(l - 90, y - 12, 78, 24), Qt.AlignRight | Qt.AlignVCenter, text)
    p.end()
    return pm, boxes


def add_boxes(v, boxes):
    gs = v._graph_set(create=True)
    for l, t, r, b in boxes:
        gs.add((l + 0.5, b + 0.5), (r + 0.5, t + 0.5))
    return gs


@pytest.mark.usefixtures("real_tesseract")
class TestSharedAxes:
    @pytest.fixture
    def figure(self, viewer_config, qtbot):
        pm, boxes = render_panels()
        v = ImageView(viewer_config, {(0, 0): pm})
        qtbot.addWidget(v)
        v.resize(1100, 760)
        v.show()
        return v, add_boxes(v, boxes)

    def test_every_graph_gets_both_axes(self, figure):
        v, gs = figure
        v._cmd_execute("graph-autorange")
        # G1 top left, G2 top right, G3 bottom left, G4 bottom right
        for name, x, y in (("G1", (0, 20), (0, 3)), ("G2", (100, 200), (0, 3)),
                           ("G3", (0, 20), (10, 30)), ("G4", (100, 200), (10, 30))):
            g = gs.find(name)
            assert (g.x.lo, g.x.hi) == pytest.approx(x, abs=0.5) and (g.y.lo, g.y.hi) == pytest.approx(y, abs=0.2), name
            assert g.x.is_set and g.y.is_set
        assert gs.find("G1").y.hi != gs.find("G3").y.hi             # the rows differ

    def test_the_message_says_where_a_range_came_from(self, figure):
        v, gs = figure
        v._cmd_execute("graph-autorange")
        msg = v._flash_msg
        assert "G1: x" in msg and "shared with G3" in msg           # G1 has no x labels, G3 is below it
        assert "G2: x" in msg and "shared with G4" in msg
        assert "labels)" in msg                                     # the outer plots were read

    def test_a_single_named_graph_looks_at_all_of_them(self, figure):
        v, gs = figure
        v._cmd_execute("graph-autorange G4")                        # the donor of G2's x
        v._cmd_execute("graph-autorange G2")
        g = gs.find("G2")
        assert (g.x.lo, g.x.hi) == pytest.approx((100, 200), abs=0.5) and "shared with G4" in v._flash_msg
        assert not g.y.is_set and "y: no usable labels" in v._flash_msg   # G1, its y donor, was not read yet
        v._cmd_execute("graph-autorange G1")
        v._cmd_execute("graph-autorange G2")                        # now G1 is there
        assert g.y.hi == pytest.approx(3, abs=0.2) and "shared with G1" in v._flash_msg

    def test_detect_then_read(self, viewer_config, qtbot):
        pm, _ = render_panels()
        v = ImageView(viewer_config, {(0, 0): pm})
        qtbot.addWidget(v)
        v.resize(1100, 760)
        v.show()
        v._cmd_execute("graph-detect")
        v._graph_accept_candidates()
        graphs = v._graph_set().graphs
        assert len(graphs) == 4 and all(g.x.is_set and g.y.is_set for g in graphs)
        assert "shared with" in v._flash_msg

    def test_ticks_that_differ_are_not_shared(self, viewer_config, qtbot):
        # the top left has six x ticks, the bottom left five: they are not the same axis
        pm, boxes = render_panels(top_xticks=(ticks(0, 4, 8, 12, 16, 20), XTICKS[1]))
        v = ImageView(viewer_config, {(0, 0): pm})
        qtbot.addWidget(v)
        v.resize(1100, 760)
        v.show()
        gs = add_boxes(v, boxes)
        v._cmd_execute("graph-autorange")
        assert not gs.find("G1").x.is_set and "G1: x: no usable labels" in v._flash_msg
        assert gs.find("G2").x.is_set and "shared with G4" in v._flash_msg       # the right column still is

    def test_labels_that_are_there_win_over_a_neighbour(self, viewer_config, qtbot):
        pm, boxes = render_panels(xlabels=(True, True), ylabels=(True, True),
                                  xticks=(ticks(0, 5, 10, 15, 20), ticks(0, 5, 10, 15, 20)),
                                  yticks=(ticks(0, 1, 2, 3), ticks(10, 20, 30)))
        v = ImageView(viewer_config, {(0, 0): pm})
        qtbot.addWidget(v)
        v.resize(1100, 760)
        v.show()
        gs = add_boxes(v, boxes)
        v._cmd_execute("graph-autorange")
        assert "shared with" not in v._flash_msg
        assert (gs.find("G2").x.lo, gs.find("G2").x.hi) == pytest.approx((0, 20), abs=0.5)


class TestSharedAxesWithoutTesseract:
    def test_nothing_is_shared_without_a_reading(self, viewer_config, qtbot, tmp_path, monkeypatch):
        (tmp_path / "empty").mkdir()
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
        pm, boxes = render_panels()
        v = ImageView(viewer_config, {(0, 0): pm})
        qtbot.addWidget(v)
        v.resize(1100, 760)
        v.show()
        gs = add_boxes(v, boxes)
        v._cmd_execute("graph-autorange")
        assert "tesseract not found" in v._flash_msg and not any(g.x.is_set for g in gs.graphs)
