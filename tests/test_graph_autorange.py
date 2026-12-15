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


def render_plot(xticks, yticks, xlog=False, ylog=False, size=(900, 560), box=BOX):
    """A plot area with ticks and number labels; *xticks* is [(value, label)], ends included."""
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
        p.drawText(QRectF(x - 40, b + 10, 80, 24), Qt.AlignHCenter | Qt.AlignTop, text)
    for v, text in yticks:
        y = b - frac(v, yticks, ylog) * (b - t)
        p.drawLine(l - 8, int(y), l - 2, int(y))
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
    return (g.x.lo, g.x.hi, g.x.log), (g.y.lo, g.y.hi, g.y.log)


def assert_axes(v, x, y, rel=0.02):
    """The ends of both axes, to *rel* of the span; log axes compare in decades."""
    for got, want, name in zip(axes_of(v), (x, y), "xy"):
        (lo, hi, log), (wlo, whi, wlog) = got, want
        assert log == wlog, f"{name}: log flag"
        f = math.log10 if log else float
        span = f(whi) - f(wlo)
        assert f(lo) == pytest.approx(f(wlo), abs=rel * span), f"{name} lo: {lo}"
        assert f(hi) == pytest.approx(f(whi), abs=rel * span), f"{name} hi: {hi}"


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
        v = make_view(render_plot(ticks(2014, 2016, 2018, 2020, 2022), ticks(1, 10, 100, 1000), ylog=True))
        v._cmd_execute("graph-autorange")
        assert_axes(v, (2014, 2022, False), (1, 1000, True))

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
        g.x.lo, g.x.hi, g.y.lo, g.y.hi = 0.0, 1.0, 0.0, 1.0       # back to uncalibrated
        (tmp_path / "empty").mkdir()
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
        v._cmd_execute("graph-autorange")
        assert "tesseract not found" in v._flash_msg and not g.calibrated
        monkeypatch.undo()                                          # PATH is back
        v._cmd_execute("graph-autorange")
        assert_axes(v, (0, 10, False), (100, 300, False))
