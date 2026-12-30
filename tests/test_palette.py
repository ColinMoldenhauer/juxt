"""The command palette that drops down after `:`."""
from __future__ import annotations

import pytest

from PySide6.QtCore import Qt

from juxt.palette import COMMAND_GROUPS
from juxt.viewer import _COMMANDS, MainWindow


@pytest.fixture
def window(viewer_config, mini_pixmaps, qtbot):
    w = MainWindow(viewer_config, mini_pixmaps, watch=False,
                   keybindings={"Ctrl+Shift+X": "crosshair"})
    qtbot.addWidget(w)
    w.resize(900, 600)
    w.show()
    qtbot.waitExposed(w)
    yield w
    w.view._cmd = None


def _press(window, qtbot, *keys):
    for key in keys:
        qtbot.keyClick(window.view, key)


def test_every_command_is_in_exactly_one_group():
    listed = [n for names in COMMAND_GROUPS.values() for n in names]
    assert sorted(listed) == sorted(_COMMANDS)


def test_drops_down_from_the_top_and_closes(window, qtbot):
    assert not window._palette.isVisible()
    qtbot.keyClicks(window.view, ":")
    palette = window._palette
    assert palette.isVisible()
    assert palette.y() == window._stack.y()
    assert palette.height() <= window._stack.height()
    assert sorted(palette.names()) == sorted(_COMMANDS)
    assert palette.selected_name() is None
    _press(window, qtbot, Qt.Key.Key_Escape)
    assert not palette.isVisible()


def test_typing_filters(window, qtbot):
    qtbot.keyClicks(window.view, ":fit")
    assert window._palette.names()[0] == "fit"
    assert window._palette.selected_name() == "fit"
    assert window._palette.prompt.text() == ":fit▌"


def test_down_and_up_move_the_selection(window, qtbot):
    qtbot.keyClicks(window.view, ":")
    names = window._palette.names()
    _press(window, qtbot, Qt.Key.Key_Down, Qt.Key.Key_Down)
    assert window._palette.selected_name() == names[1]
    _press(window, qtbot, Qt.Key.Key_Up)
    assert window._palette.selected_name() == names[0]
    _press(window, qtbot, Qt.Key.Key_Up)
    assert window._palette.selected_name() == names[-1]
    assert window.view.pos == [0, 0]   # the image did not move


def test_shows_the_bound_key(window, qtbot):
    qtbot.keyClicks(window.view, ":crosshair")
    item = window._palette.list.selectedItems()[0]
    assert item.text(2) == "Ctrl+Shift+X"


def test_click_runs_the_command(window, qtbot):
    qtbot.keyClicks(window.view, ":cross")
    window._palette.row_clicked.emit(0)
    assert window.view._crosshair
    assert not window._palette.isVisible()


def test_options_are_listed_in_the_palette(window, qtbot):
    qtbot.keyClicks(window.view, ":mode ")
    assert window._palette.names() == ["tap", "seek", "pin"]


@pytest.mark.parametrize("typed, prompt", [
    (":background #123", ":background #123▌"),
    (":write out.yaml", ":write out.yaml▌"),
    (":grid sensor 2x2", ":grid sensor 2x2▌"),
    (":subset sensor ", ":subset sensor▌"),
])
def test_arguments_are_typed_in_the_palette(window, qtbot, typed, prompt):
    idle = window._status_label._full_plain
    qtbot.keyClicks(window.view, typed)
    assert window._palette.isVisible()
    if typed.startswith(":subset"):
        _press(window, qtbot, Qt.Key.Key_Return)
        assert window._palette.prompt_text.startswith(":subset sensor  ")
    else:
        assert window._palette.prompt_text == prompt
    assert window._status_label._full_plain == idle   # nothing about it below


def test_the_subset_question_is_asked_in_the_palette(window):
    window.view._pattern_choice = {"found": {}, "valid": {
        c: window.view.config for c in ("keep", "ignore")}}
    window._update_status()
    assert "keep subset" in window._palette.prompt_text
    assert window._palette.isVisible()
    window.view._pattern_choice = None
    window._update_status()
    assert not window._palette.isVisible()


def test_typed_commands_come_first_next_time(window, qtbot):
    qtbot.keyClicks(window.view, ":version")
    _press(window, qtbot, Qt.Key.Key_Return)
    qtbot.keyClicks(window.view, ":")
    assert window._palette.names()[0] == "version"
    assert window._palette.names().count("version") == 1
    assert window._palette.list.topLevelItem(0).text(0) == "Recently used"
