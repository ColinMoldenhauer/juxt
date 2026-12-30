"""`:background` and `appearance.background`: the colour behind the images."""
from __future__ import annotations

import pytest

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QDialog

from juxt import theme
from juxt.color import format_color, parse_color
from juxt.settings import load_settings
from juxt.viewer import MainWindow


@pytest.mark.parametrize("text, rgba", [
    ("#ff8000", (255, 128, 0, 255)),
    ("FF8000", (255, 128, 0, 255)),
    ("#ff800080", (255, 128, 0, 128)),
    ("f80", (255, 136, 0, 255)),
    ("#f808", (255, 136, 0, 136)),
    ("255 128 0", (255, 128, 0, 255)),
    ("255,128,0,64", (255, 128, 0, 64)),
    ("rgb(255, 128, 0)", (255, 128, 0, 255)),
    ("RGBA(255, 128, 0, 0.5)", (255, 128, 0, 128)),
    ("0 0 0 50%", (0, 0, 0, 128)),
    ("default", None),
])
def test_parse_color(text, rgba):
    assert parse_color(text) == rgba


@pytest.mark.parametrize("text", [
    "", "red", "#12345", "1 2", "256 0 0", "-1 0 0", "1 2 3 4 5",
    "0 0 0 1.5", "rgb(fff)",
])
def test_parse_color_rejects(text):
    with pytest.raises(ValueError):
        parse_color(text)


def test_format_color_round_trips():
    for text in ("#102030", "#10203040", "default"):
        assert format_color(parse_color(text)) == text


@pytest.mark.parametrize("yaml_value, expected", [
    ('"#ABC"', "#aabbcc"),
    ("10, 20, 30", "#0a141e"),
    ("[10, 20, 30]", "#0a141e"),
    ("default", "default"),
    ("#abc", "default"),      # unquoted: a YAML comment
    ("123456", "default"),    # unquoted digits: a number
    ("nonsense", "default"),
])
def test_setting(tmp_path, yaml_value, expected):
    path = tmp_path / "settings.yaml"
    path.write_text(f"appearance:\n  background: {yaml_value}\n")
    assert load_settings(path, write=False).background == expected


def test_new_settings_file_has_the_default(tmp_path):
    path = tmp_path / "settings.yaml"
    load_settings(path)
    assert "background: default" in path.read_text()
    assert load_settings(path).background == "default"


def _canvas(view) -> str:
    return view.backgroundBrush().color().name()


class TestCommand:
    def test_sets_and_resets(self, image_view):
        image_view._cmd_execute("background 10 20 30")
        assert _canvas(image_view) == "#0a141e"
        image_view._cmd_execute("background default")
        assert _canvas(image_view) == theme.DARK.canvas

    def test_translucent_mixes_with_the_theme(self, image_view):
        image_view._cmd_execute("background #ffffff00")
        assert _canvas(image_view) == theme.DARK.canvas

    def test_invalid_argument_changes_nothing(self, image_view):
        image_view._cmd_execute("background nonsense")
        assert _canvas(image_view) == theme.DARK.canvas

    def test_grid_panes_follow(self, image_view):
        image_view._cmd_execute("background #123456")
        image_view._cmd_execute("grid")
        cells = image_view._grid_widget._cells
        assert {c.backgroundBrush().color().name() for c in cells} == {"#123456"}
        image_view._cmd_execute("background #654321")
        assert {c.backgroundBrush().color().name() for c in cells} == {"#654321"}

    @pytest.mark.parametrize("typed", [":backg\r", ":backg \r"])
    def test_bare_opens_the_picker(self, image_view, qtbot, monkeypatch, typed):
        opened = []
        monkeypatch.setattr(image_view, "pick_background", lambda: opened.append(True))
        qtbot.keyClicks(image_view, typed[:-1])
        qtbot.keyClick(image_view, Qt.Key.Key_Return)
        assert opened == [True]

    def test_typed_colour_with_spaces(self, image_view, qtbot):
        qtbot.keyClicks(image_view, ":background 1 2 3")
        qtbot.keyClick(image_view, Qt.Key.Key_Tab)
        qtbot.keyClick(image_view, Qt.Key.Key_Return)
        assert _canvas(image_view) == "#010203"


class TestPicker:
    @pytest.mark.parametrize("accept, expected", [
        (True, "#336699"), (False, "#101010"),
    ])
    def test_preview_accept_and_cancel(self, image_view, monkeypatch, accept, expected):
        image_view._cmd_execute("background #101010")

        def _exec(dlg):
            dlg.setCurrentColor(QColor("#336699"))
            assert _canvas(image_view) == "#336699"   # previewed
            return QDialog.DialogCode.Accepted if accept else QDialog.DialogCode.Rejected

        monkeypatch.setattr(QColorDialog, "exec", _exec)
        image_view._cmd_execute("background")
        assert _canvas(image_view) == expected


class TestSession:
    def test_setting_applies_and_survives_a_theme_switch(
            self, viewer_config, mini_pixmaps, qtbot):
        w = MainWindow(viewer_config, mini_pixmaps, watch=False, background="#112233")
        qtbot.addWidget(w)
        assert _canvas(w.view) == "#112233"
        w.view._cmd_execute("theme light")
        assert _canvas(w.view) == "#112233"

    def test_settings_reload_keeps_the_command_until_the_file_changes(
            self, viewer_config, mini_pixmaps, qtbot, tmp_path, monkeypatch):
        path = tmp_path / "settings.yaml"
        path.write_text('appearance:\n  background: "#111111"\n')
        monkeypatch.setattr("juxt.viewer.SETTINGS_PATH", path)
        w = MainWindow(viewer_config, mini_pixmaps, watch=False, background="#111111")
        qtbot.addWidget(w)
        w.view._cmd_execute("background #222222")
        w._on_settings_changed(str(path))
        assert _canvas(w.view) == "#222222"
        path.write_text('appearance:\n  background: "#333333"\n')
        w._on_settings_changed(str(path))
        assert _canvas(w.view) == "#333333"
