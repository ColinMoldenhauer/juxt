"""`:reload` keeps the subset the command line asked for (issue #72)."""
from __future__ import annotations

import pytest

from PySide6.QtGui import QPixmap

from juxt.__main__ import _picked_pins
from juxt.config import Config, _auto_keys
from juxt.detect import _axes_from_local_template, axes_from_templates, parse_pins
from juxt.viewer import ImageView

from conftest import make_png


def _write(tmp_path, *names):
    for name in names:
        (tmp_path / name).write_bytes(make_png())


def _view(qtbot, template, pins):
    pins = parse_pins(pins)
    template, axes = _axes_from_local_template(template, pinned=pins)
    view = ImageView(Config(template=template, axes=axes, keys=_auto_keys(axes)),
                     {}, pins=pins)
    qtbot.addWidget(view)
    return view


def _reload(view, qtbot):
    view._do_reload()
    qtbot.waitUntil(lambda: not view._reload_in_progress, timeout=5000)


@pytest.fixture
def plots(tmp_path):
    _write(tmp_path, "A_1.png", "A_2.png", "B_1.png", "B_2.png")
    return str(tmp_path / "{s}_{d}.png")


def test_pinned_axis_stays_narrow_and_free_axis_grows(plots, tmp_path, qtbot):
    view = _view(qtbot, plots, {"s": ["A"]})
    _write(tmp_path, "A_3.png", "C_1.png")
    _reload(view, qtbot)
    assert view.axis_values == [["A"], ["1", "2", "3"]]


def test_glob_pin_picks_up_new_matches(plots, tmp_path, qtbot):
    view = _view(qtbot, plots, {"s": ["[AC]"]})
    _write(tmp_path, "C_1.png")
    _reload(view, qtbot)
    assert view.axis_values[0] == ["A", "C"]


def test_without_pins_everything_is_found(plots, tmp_path, qtbot):
    view = _view(qtbot, plots, {})
    _write(tmp_path, "C_1.png")
    _reload(view, qtbot)
    assert view.axis_values[0] == ["A", "B", "C"]


def test_an_edited_pinned_axis_keeps_the_edit(plots, tmp_path, qtbot):
    view = _view(qtbot, plots, {"s": ["A", "B"]})
    view._cmd_execute("remove-value s A")
    _reload(view, qtbot)
    assert view.axis_values[0] == ["B"]


def test_removing_a_pinned_axis_drops_its_pin(plots, qtbot):
    view = _view(qtbot, plots, {"s": ["A"]})
    view._cmd_execute("remove-axis s")
    assert view._pins == {}


@pytest.mark.parametrize("subset, expected", [
    ("--keep-subset", ["A"]), ("--ignore-subset", ["A", "B", "C"]),
])
def test_pattern_change(plots, tmp_path, qtbot, subset, expected):
    view = _view(qtbot, plots, {"s": ["A"]})
    view._cmd_execute(f"pattern {tmp_path}/{{s}}_{{d}}.png {subset}")
    qtbot.waitUntil(lambda: not view._reload_in_progress, timeout=5000)
    _write(tmp_path, "C_1.png")
    _reload(view, qtbot)
    assert view.axis_values[0] == expected


def test_several_templates(tmp_path, qtbot):
    _write(tmp_path, "map_A.png", "map_B.png", "ts_A.png", "ts_B.png")
    templates = {"map": str(tmp_path / "map_{s}.png"), "ts": str(tmp_path / "ts_{s}.png")}
    pins = {"s": ["A"]}
    resolved, axes = axes_from_templates(templates, pinned=pins)
    axes = {"template": list(resolved), **axes}
    view = ImageView(Config(template=resolved["map"], axes=axes, keys=_auto_keys(axes),
                            templates=resolved, template_axis="template"),
                     {}, pins=pins)
    qtbot.addWidget(view)
    _reload(view, qtbot)
    assert view.axis_values == [["map", "ts"], ["A"]]


def test_picker_choice_becomes_the_pins():
    found = {"s": ["A", "B", "C"], "d": ["1", "2"], "root": ["x/y"]}
    chosen = {"s": ["B"], "d": ["1", "2"], "root": ["x/y"]}
    pins = {"s": ["A"], "root": ["x/y"]}
    assert _picked_pins(pins, {"s": ["A"]}, found, chosen) == {
        "root": ["x/y"], "s": ["B"]}
