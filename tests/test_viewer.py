"""Widget tests for juxt/viewer.py using pytest-qt."""
from __future__ import annotations

import pytest

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QPixmap, QTextCursor
from PySide6.QtWidgets import QApplication

from juxt import theme as _theme
from juxt.viewer import ImageView, NavMode


# ---------------------------------------------------------------------------
# Universal navigation — these work identically in all three modes
# ---------------------------------------------------------------------------

class TestArrowNavigation:
    def test_right_advances_h_axis(self, image_view, qtbot):
        assert image_view.pos == [0, 0]
        qtbot.keyClick(image_view, Qt.Key.Key_Right)
        assert image_view.pos == [1, 0]

    def test_left_retreats_h_axis(self, image_view, qtbot):
        # From index 0, going left wraps to index 1 (last value)
        qtbot.keyClick(image_view, Qt.Key.Key_Left)
        assert image_view.pos[0] == 1

    def test_right_wraps_at_boundary(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Right)  # 0 → 1
        qtbot.keyClick(image_view, Qt.Key.Key_Right)  # 1 → 0 (wrap)
        assert image_view.pos[0] == 0

    def test_down_advances_v_axis(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Down)
        assert image_view.pos == [0, 1]

    def test_up_retreats_v_axis(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Up)
        assert image_view.pos[1] == 1  # wraps from 0 to last

    def test_arrow_keys_do_not_force_sidebar_scroll(self, image_view, qtbot):
        """Arrow-key stepping must not ask the info sidebar to jump to the
        new value -- only letter-shortcut stepping (tap mode) does that."""
        qtbot.keyClick(image_view, Qt.Key.Key_Right)
        assert image_view._sidebar_target is None


class TestSpacebarToggle:
    def test_spacebar_toggles_to_prev(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Right)   # pos=[1,0], prev=[0,0]
        qtbot.keyClick(image_view, Qt.Key.Key_Space)   # pos=[0,0], prev=[1,0]
        assert image_view.pos == [0, 0]

    def test_spacebar_is_reversible(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Right)   # pos=[1,0]
        qtbot.keyClick(image_view, Qt.Key.Key_Space)   # back to [0,0]
        qtbot.keyClick(image_view, Qt.Key.Key_Space)   # back to [1,0]
        assert image_view.pos == [1, 0]

    def test_spacebar_noop_without_prev(self, image_view, qtbot):
        assert image_view.prev is None
        qtbot.keyClick(image_view, Qt.Key.Key_Space)
        assert image_view.pos == [0, 0]  # unchanged


class TestHomeEndJump:
    def test_home_jumps_to_first(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Right)   # pos=[1,0]
        qtbot.keyClick(image_view, Qt.Key.Key_Home)
        assert image_view.pos[0] == 0

    def test_end_jumps_to_last(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_End)
        last = len(image_view.axis_values[image_view._h_axis()]) - 1
        assert image_view.pos[0] == last


class TestDigitJump:
    def test_key_1_jumps_to_index_0(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Right)   # pos=[1,0]
        qtbot.keyClick(image_view, Qt.Key.Key_1)
        assert image_view.pos[0] == 0

    def test_key_2_jumps_to_index_1(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_2)
        assert image_view.pos[0] == 1

    def test_out_of_range_digit_is_noop(self, image_view, qtbot):
        # sensor axis has 2 values; key 9 (index 8) is out of range
        qtbot.keyClick(image_view, Qt.Key.Key_9)
        assert image_view.pos[0] == 0


class TestStateChangedSignal:
    def test_right_arrow_emits_state_changed(self, image_view, qtbot):
        with qtbot.waitSignal(image_view.state_changed, timeout=1000):
            qtbot.keyClick(image_view, Qt.Key.Key_Right)

    def test_spacebar_emits_state_changed_after_navigate(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Right)
        with qtbot.waitSignal(image_view.state_changed, timeout=1000):
            qtbot.keyClick(image_view, Qt.Key.Key_Space)


class TestNavigateEnsureVisible:
    """_navigate()'s ensure_visible flag: what tells the info sidebar to
    force-scroll the newly selected value into view (see TestTapMode /
    TestArrowNavigation for which key bindings pass it)."""

    def test_default_does_not_set_sidebar_target(self, image_view):
        image_view._navigate(0, 1)
        assert image_view._sidebar_target is None

    def test_ensure_visible_sets_sidebar_target_to_new_position(self, image_view):
        image_view._navigate(0, 1, ensure_visible=True)
        assert image_view._sidebar_target == (0, image_view.pos[0])

    def test_ensure_visible_target_tracks_the_navigated_axis(self, image_view):
        image_view._navigate(1, 1, ensure_visible=True)
        assert image_view._sidebar_target == (1, image_view.pos[1])


# ---------------------------------------------------------------------------
# Mode 0 — CASE_SENSITIVE (default)
# ---------------------------------------------------------------------------

class TestTapMode:
    def test_lowercase_advances_axis(self, image_view, qtbot):
        assert image_view.nav_mode == NavMode.TAP  # default mode
        qtbot.keyClick(image_view, Qt.Key.Key_S)
        assert image_view.pos[0] == 1  # sensor advanced

    def test_uppercase_retreats_axis(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Right)   # pos[0]=1
        qtbot.keyClick(image_view, Qt.Key.Key_S, Qt.ShiftModifier)  # sensor back
        assert image_view.pos[0] == 0

    def test_lowercase_also_updates_focus(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_D)   # date axis
        assert image_view._h_axis() == 1           # date is now h_axis

    def test_ctrl_letter_opens_value_picker(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_S, Qt.ControlModifier)
        assert image_view._sel is not None
        assert image_view._sel["phase"] == "value"
        assert image_view._sel["axis_idx"] == 0  # sensor

    def test_letter_shortcut_forces_sidebar_scroll(self, image_view, qtbot):
        """Letter-shortcut stepping asks the info sidebar to keep the newly
        selected value visible, unlike arrow-key stepping."""
        qtbot.keyClick(image_view, Qt.Key.Key_S)
        assert image_view._sidebar_target == (0, image_view.pos[0])


# ---------------------------------------------------------------------------
# Mode 2 — TWIN
# ---------------------------------------------------------------------------

class TestPinMode:
    @pytest.fixture(autouse=True)
    def set_pin(self, image_view):
        image_view.nav_mode = NavMode.PIN

    def test_letter_key_focuses_axis_without_moving(self, image_view, qtbot):
        initial_pos = list(image_view.pos)
        qtbot.keyClick(image_view, Qt.Key.Key_D)   # focus date
        assert image_view.pos == initial_pos       # no navigation

    def test_letter_key_updates_h_axis_binding(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_D)   # focus date (axis 1)
        assert image_view._h_axis() == 1

    def test_right_arrow_follows_focus(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_D)   # focus date
        qtbot.keyClick(image_view, Qt.Key.Key_Right)
        assert image_view.pos[1] == 1              # date moved
        assert image_view.pos[0] == 0              # sensor unchanged

    def test_refocus_changes_arrow_binding(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_D)   # h=date, v=sensor
        qtbot.keyClick(image_view, Qt.Key.Key_S)   # h=sensor, v=date
        assert image_view._h_axis() == 0           # back to sensor

    def test_ctrl_letter_opens_value_picker(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_D, Qt.ControlModifier)
        assert image_view._sel is not None
        assert image_view._sel["axis_idx"] == 1    # date


# ---------------------------------------------------------------------------
# Mode 1 — MULTI_SELECT
# ---------------------------------------------------------------------------

class TestSeekMode:
    @pytest.fixture(autouse=True)
    def set_seek(self, image_view):
        image_view.nav_mode = NavMode.SEEK

    def test_letter_opens_axis_search(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_S)
        # "sensor" is the unique match for "s" → auto-commits, enters value phase
        assert image_view._sel is not None
        assert image_view._sel["phase"] == "value"
        assert image_view._sel["axis_idx"] == 0

    def test_second_letter_completes_value_selection(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_S)    # → value phase for sensor
        qtbot.keyClick(image_view, Qt.Key.Key_B)    # "b" matches "B" uniquely → commit
        assert image_view._sel is None
        assert image_view.pos[0] == 1               # "B" is index 1

    def test_escape_cancels_selection(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_S)    # opens search
        qtbot.keyClick(image_view, Qt.Key.Key_Escape)
        assert image_view._sel is None

    def test_backspace_on_empty_value_query_returns_to_axis(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_S)    # → value phase, query=""
        qtbot.keyClick(image_view, Qt.Key.Key_Backspace)
        assert image_view._sel["phase"] == "axis"


# ---------------------------------------------------------------------------
# Command mode
# ---------------------------------------------------------------------------

class TestCommandMode:
    def test_colon_opens_command_mode(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Colon)
        assert image_view._cmd is not None
        assert image_view._cmd["phase"] == "verb"

    def test_escape_closes_command_mode(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Colon)
        qtbot.keyClick(image_view, Qt.Key.Key_Escape)
        assert image_view._cmd is None

    def test_ctrl_c_cancels_command_mode(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Colon)
        qtbot.keyClick(image_view, Qt.Key.Key_C, Qt.ControlModifier)
        assert image_view._cmd is None

    def test_execute_zoom_sets_transform(self, image_view):
        image_view._cmd_execute("zoom 50")
        assert abs(image_view.transform().m11() - 0.5) < 1e-6

    def test_execute_zoom_100_is_identity(self, image_view):
        image_view._cmd_execute("zoom 50")   # set to 50%
        image_view._cmd_execute("zoom 100")  # back to 100%
        assert abs(image_view.transform().m11() - 1.0) < 1e-6

    def test_execute_mode_pin(self, image_view):
        image_view._cmd_execute("mode pin")
        assert image_view.nav_mode == NavMode.PIN

    def test_execute_mode_seek(self, image_view):
        image_view._cmd_execute("mode seek")
        assert image_view.nav_mode == NavMode.SEEK

    def test_execute_mode_tap(self, image_view):
        image_view._cmd_execute("mode pin")   # change away first
        image_view._cmd_execute("mode tap")
        assert image_view.nav_mode == NavMode.TAP

    def test_execute_switch_last(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_Right)   # pos=[1,0], prev=[0,0]
        image_view._cmd_execute("switch-last")
        assert image_view.pos == [0, 0]

    def test_execute_fit_does_not_raise(self, image_view):
        image_view._cmd_execute("fit")   # just ensure no exception

    def test_execute_fit_height_does_not_raise(self, image_view):
        image_view._cmd_execute("fit height")

    def test_execute_fit_width_does_not_raise(self, image_view):
        image_view._cmd_execute("fit width")

    def test_execute_fit_off_does_not_raise(self, image_view):
        image_view._cmd_execute("fit-off")

    def test_execute_q_alias(self, image_view):
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        # ':q' is an alias for 'quit' — patch quit so the test process doesn't exit
        with patch.object(QApplication.instance(), "quit") as mock_quit:
            image_view._cmd_execute("q")
            mock_quit.assert_called_once()


# ---------------------------------------------------------------------------
# Focus stack
# ---------------------------------------------------------------------------

class TestFocusStack:
    def test_initial_focus_stack(self, image_view):
        assert image_view.focus_stack == [0, 1]

    def test_h_axis_is_first_in_stack(self, image_view):
        assert image_view._h_axis() == image_view.focus_stack[0]

    def test_v_axis_is_second_in_stack(self, image_view):
        assert image_view._v_axis() == image_view.focus_stack[1]

    def test_navigate_stores_prev(self, image_view, qtbot):
        old_pos = list(image_view.pos)
        qtbot.keyClick(image_view, Qt.Key.Key_Right)
        assert image_view.prev == old_pos


# ---------------------------------------------------------------------------
# Info sidebar: clickable values
# ---------------------------------------------------------------------------

class TestInfoPanelLinks:
    def _panel(self, image_view, qtbot):
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.value_clicked.connect(image_view.goto_value)
        panel.refresh(image_view)
        return panel

    def test_href_roundtrip(self):
        from juxt.viewer import _parse_value_href, _value_href

        assert _parse_value_href(_value_href(2, 7)) == (2, 7)
        assert _parse_value_href("https://example.com") is None

    def test_every_value_is_a_link(self, image_view, qtbot):
        html = self._panel(image_view, qtbot).toHtml()
        for i, vals in enumerate(image_view.axis_values):
            for j in range(len(vals)):
                assert f'href="juxt:value/{i}/{j}"' in html

    def _click_path(self, panel, image_view, qtbot, modifier):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest

        panel.resize(400, 600)
        panel.show()
        qtbot.waitExposed(panel)
        cur = panel.document().find(image_view._key_to_path(image_view._key()))
        assert not cur.isNull()
        cur.setPosition(cur.selectionStart())   # find() leaves the cursor at the end
        rect = panel.cursorRect(cur)
        pos = QPoint(rect.left() + 3, rect.center().y())
        QTest.mouseClick(panel.viewport(), Qt.MouseButton.LeftButton, modifier, pos)

    def test_path_click_copies(self, image_view, qtbot):
        from PySide6.QtCore import Qt

        panel = self._panel(image_view, qtbot)
        with qtbot.waitSignal(panel.path_clicked, timeout=500):
            self._click_path(panel, image_view, qtbot, Qt.KeyboardModifier.NoModifier)

    def test_ctrl_click_on_path_reveals(self, image_view, qtbot):
        from PySide6.QtCore import Qt

        panel = self._panel(image_view, qtbot)
        with qtbot.waitSignal(panel.path_reveal_clicked, timeout=500):
            self._click_path(panel, image_view, qtbot, Qt.KeyboardModifier.ControlModifier)

    def test_reveal_path_hands_the_current_file_to_the_file_manager(
        self, image_view, monkeypatch
    ):
        seen = []
        monkeypatch.setattr("juxt.viewer._reveal_in_file_manager",
                            lambda p: seen.append(p) or True)
        image_view.reveal_path()
        assert seen == [image_view._key_to_path(image_view._key())]

    def test_click_navigates(self, image_view, qtbot):
        panel = self._panel(image_view, qtbot)
        panel.value_clicked.emit(1, 1)
        assert image_view.pos == [0, 1]

    def test_click_focuses_axis(self, image_view, qtbot):
        panel = self._panel(image_view, qtbot)
        panel.value_clicked.emit(1, 1)
        assert image_view.focus_stack[0] == 1

    def test_click_stores_prev(self, image_view, qtbot):
        panel = self._panel(image_view, qtbot)
        old_pos = list(image_view.pos)
        panel.value_clicked.emit(0, 1)
        assert image_view.prev == old_pos

    def test_click_on_current_value_keeps_prev(self, image_view, qtbot):
        panel = self._panel(image_view, qtbot)
        panel.value_clicked.emit(0, 0)  # already the current value
        assert image_view.prev is None
        assert image_view.pos == [0, 0]

    def test_out_of_range_click_is_ignored(self, image_view, qtbot):
        panel = self._panel(image_view, qtbot)
        panel.value_clicked.emit(0, 99)
        panel.value_clicked.emit(9, 0)
        assert image_view.pos == [0, 0]

    def test_current_value_uses_highlight_colour(self, image_view, qtbot):
        from juxt import theme

        panel = self._panel(image_view, qtbot)
        colours = _anchor_colours(panel)
        cur_hrefs = {
            f"juxt:value/{i}/{image_view.pos[i]}"
            for i in range(len(image_view.axis_values))
        }
        hl = QColor(theme.current().accent).name()
        assert cur_hrefs, "no axes to check"
        value_colours = {h: c for h, c in colours.items() if h.startswith("juxt:value/")}
        assert value_colours, "no value links found"
        for href, colour in value_colours.items():
            expected = hl if href in cur_hrefs else QColor(theme.current().text).name()
            assert colour == expected, f"{href}: {colour} != {expected}"

    def test_custom_highlight_format_applies(self, image_view, qtbot):
        from juxt.settings import parse_highlight

        panel = self._panel(image_view, qtbot)
        panel.set_highlight(parse_highlight("bold #f80:«{}»"))
        panel.refresh(image_view)
        html = panel.toHtml()
        cur = image_view.axis_values[0][image_view.pos[0]]
        assert f"«{cur}»" in html
        colours = _anchor_colours(panel)
        assert colours[f"juxt:value/0/{image_view.pos[0]}"] == QColor("#f80").name()


# ---------------------------------------------------------------------------
# Info sidebar: value-list layout (inline vs. one-per-line)
# ---------------------------------------------------------------------------

@pytest.fixture
def value_list_view(qtbot):
    """ImageView with one short axis, one axis holding a spaced value, and
    one axis holding a long value — enough to exercise every list-mode trigger."""
    from itertools import product as _product

    from juxt.config import Config, _auto_keys
    from juxt.viewer import ImageView
    from PySide6.QtGui import QColor, QPixmap

    axes = {
        "short": ["A", "B"],
        "spacey": ["has space", "ok"],
        "long": ["x" * 25, "y"],
    }
    config = Config(
        template="fake/{short}_{spacey}_{long}.png",
        axes=axes, keys=_auto_keys(axes),
    )
    pixmaps = {}
    for i, j, k in _product(range(2), range(2), range(2)):
        pm = QPixmap(10, 10)
        pm.fill(QColor(10, 10, 10))
        pixmaps[(i, j, k)] = pm

    v = ImageView(config, pixmaps)
    qtbot.addWidget(v)
    return v


class TestInfoPanelValueList:
    def _panel(self, view, qtbot, separator="  ", list_larger_than=20):
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.set_value_list_style(separator, list_larger_than)
        panel.refresh(view)
        return panel

    def test_short_values_stay_inline(self, value_list_view, qtbot):
        html = self._panel(value_list_view, qtbot).toHtml()
        # Both "A" and "B" links must appear on the same line (no <br> between them).
        a = html.index('href="juxt:value/0/0"')
        b = html.index('href="juxt:value/0/1"')
        assert "<br" not in html[a:b]

    def test_value_with_space_switches_to_list(self, value_list_view, qtbot):
        html = self._panel(value_list_view, qtbot).toHtml()
        a = html.index('href="juxt:value/1/0"')
        b = html.index('href="juxt:value/1/1"')
        assert "<br" in html[a:b]

    def test_value_over_threshold_switches_to_list(self, value_list_view, qtbot):
        html = self._panel(value_list_view, qtbot).toHtml()
        a = html.index('href="juxt:value/2/0"')
        b = html.index('href="juxt:value/2/1"')
        assert "<br" in html[a:b]

    def test_custom_threshold_keeps_long_value_inline(self, value_list_view, qtbot):
        html = self._panel(value_list_view, qtbot, list_larger_than=100).toHtml()
        a = html.index('href="juxt:value/2/0"')
        b = html.index('href="juxt:value/2/1"')
        assert "<br" not in html[a:b]

    def test_custom_separator_used_when_inline(self, value_list_view, qtbot):
        html = self._panel(value_list_view, qtbot, separator=" -- ").toHtml()
        a = html.index('href="juxt:value/0/0"')
        b = html.index('href="juxt:value/0/1"')
        assert "--" in html[a:b]

    def test_default_style_matches_settings_defaults(self):
        from juxt.settings import Settings

        assert Settings().sidebar_separator == "  "
        assert Settings().sidebar_list_larger_than == 20

    def test_axis_block_position_stable_across_path_lengths(self, value_list_view, qtbot):
        """The path line's reserved height must keep the first axis block in
        the same place whether the current path is short or long — this is
        what stops the sidebar from jumping when clicking a value link."""
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.resize(160, 400)
        panel.show()
        qtbot.waitExposed(panel)

        def top_of_first_axis() -> float:
            doc = panel.document()
            cur = doc.find("short")  # first axis name's own text
            assert not cur.isNull()
            # cursorRect (not blockBoundingRect) is required here: the path
            # line and every axis row share one QTextDocument block (<br>
            # doesn't start a new block), so only a cursor-position query
            # reflects where a wrapped line actually landed.
            return panel.cursorRect(cur).top()

        value_list_view.pos = [0, 0, 0]  # long path: A_has space_xxxxxxxxxxxxxxxxxxxxxxxxx
        panel.refresh(value_list_view)
        top_long = top_of_first_axis()

        value_list_view.pos = [1, 1, 1]  # short path: B_ok_y
        panel.refresh(value_list_view)
        top_short = top_of_first_axis()

        assert top_long == top_short

    def test_reserved_lines_track_width(self, value_list_view, qtbot):
        """The reservation must actually track the widest possible path at
        the current width, not some arbitrary constant."""
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.resize(160, 400)
        panel.show()
        qtbot.waitExposed(panel)
        panel.refresh(value_list_view)

        narrow_lines = panel._worst_case_line_count(panel._worst_case_path(value_list_view))
        panel.resize(600, 400)
        panel.refresh(value_list_view)
        wide_lines = panel._worst_case_line_count(panel._worst_case_path(value_list_view))
        # A wider panel needs fewer wrapped lines for the same worst-case text.
        assert wide_lines <= narrow_lines

    def test_worst_case_path_uses_longest_value_per_axis(self, value_list_view):
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        worst = panel._worst_case_path(value_list_view)
        assert worst == "fake/A_has space_" + "x" * 25 + ".png"


# ---------------------------------------------------------------------------
# Fit mode follows the image; :fit-off ends it
# ---------------------------------------------------------------------------

@pytest.fixture
def sized_view(qtbot):
    """Two sensors with differently sized images, and two dates sharing one
    size, in an 800x600 window."""
    from itertools import product as _product

    from juxt.config import Config, _auto_keys
    from juxt.viewer import ImageView
    from PySide6.QtGui import QColor, QPixmap

    axes = {"sensor": ["small", "big"], "date": ["d1", "d2"]}
    cfg = Config(template="f/{sensor}_{date}.png", axes=axes, keys=_auto_keys(axes))
    sizes = {0: (400, 200), 1: (1600, 1200)}
    pms = {}
    for i, j in _product(range(2), range(2)):
        pm = QPixmap(*sizes[i])
        pm.fill(QColor(10 + 60 * i, 10 + 60 * j, 10))
        pms[(i, j)] = pm
    v = ImageView(cfg, pms)
    qtbot.addWidget(v)
    v.resize(800, 600)
    v.show()
    return v


def _fitted_scale(v):
    """Scale at which the current image fills the viewport."""
    pm = v._item.pixmap()
    return min(v.viewport().width() / pm.width(), v.viewport().height() / pm.height())


class TestFitFollowsImage:
    def test_fit_mode_refits_when_the_image_size_changes(self, sized_view):
        v = sized_view
        v.fit_image()
        v._navigate(0, 1)                          # small -> big
        assert v.transform().m11() == pytest.approx(_fitted_scale(v), rel=0.02)
        assert v._fit == "image"

    def test_height_fit_is_kept_across_a_size_change(self, sized_view):
        v = sized_view
        v.fit_height()
        v._navigate(0, 1)
        assert v._fit == "height"
        assert v.transform().m11() == pytest.approx(v.viewport().height() / 1200, rel=0.02)

    def test_same_size_image_keeps_the_view(self, sized_view):
        """Flipping through congruent plots must not undo a pan."""
        v = sized_view
        v.fit_width()
        v._navigate(0, 1)                          # big image: taller than the viewport
        bar = v.verticalScrollBar()
        assert bar.maximum() > 0
        bar.setValue(bar.maximum())                # the bottom, not where a refit centres it
        panned = bar.value()
        assert panned != (bar.minimum() + bar.maximum()) // 2
        v._navigate(1, 1)                          # d1 -> d2, same size
        assert bar.value() == panned

    def test_no_refit_when_fit_is_off(self, sized_view):
        v = sized_view
        v.fit_image()
        v.fit_off()
        scale = v.transform().m11()
        v._navigate(0, 1)
        assert v.transform().m11() == scale

    def test_zoomed_view_is_not_refitted(self, sized_view):
        v = sized_view
        v.fit_image()
        v.set_zoom(100)
        v._navigate(0, 1)
        assert v.transform().m11() == pytest.approx(1.0)


class TestGridCommands:
    def _type(self, v, qtbot, text):
        qtbot.keyClicks(v, text)
        qtbot.keyClick(v, Qt.Key.Key_Return)

    def test_grid_off_leaves_grid_view(self, sized_view):
        v = sized_view
        v._cmd_execute("grid sensor")
        assert v._grid_axis is not None
        v._cmd_execute("grid-off")
        assert v._grid_axis is None and v._grid_widget is None
        assert v._flash_msg == "grid off"

    def test_grid_off_outside_grid_says_so(self, sized_view):
        v = sized_view
        v._cmd_execute("grid-off")
        assert v._flash_msg == "not in grid mode"

    def test_grid_off_is_listed_and_typeable(self, sized_view, qtbot):
        from juxt.viewer import _COMMAND_HELP, _COMMANDS

        assert "grid-off" in _COMMANDS and "grid-off" in _COMMAND_HELP
        v = sized_view
        v._cmd_execute("grid sensor")
        self._type(v, qtbot, ":grid-off")
        assert v._grid_axis is None

    def test_one_by_one_layout_gives_a_single_pane(self, sized_view):
        v = sized_view
        v._cmd_execute("grid sensor")
        v._cmd_execute("grid-layout 1x1")
        assert v._grid_layout == (1, 1)
        assert len(v._grid_slots) == 1
        assert (v._grid_widget._rows, v._grid_widget._cols) == (1, 1)

    def test_layout_typed_in_one_line_is_applied(self, sized_view, qtbot):
        """The space after the command name opens its argument, so the whole
        line works as typed instead of being dropped as an unknown command."""
        v = sized_view
        v._cmd_execute("grid sensor")
        self._type(v, qtbot, ":grid-layout 1x1")
        assert v._grid_layout == (1, 1)
        assert len(v._grid_slots) == 1

    def test_layout_typed_with_a_fuzzy_name(self, sized_view, qtbot):
        v = sized_view
        v._cmd_execute("grid sensor")
        self._type(v, qtbot, ":gridl 1x2")
        assert v._grid_layout == (1, 2)

    def test_space_after_a_command_opens_its_argument(self, sized_view, qtbot):
        v = sized_view
        qtbot.keyClicks(v, ":grid-layout ")
        assert v._cmd["phase"] == "arg" and v._cmd["verb"] == "grid-layout"
        assert v._cmd["query"] == ""

    def test_space_after_a_command_without_arguments_is_ignored(self, sized_view, qtbot):
        v = sized_view
        qtbot.keyClicks(v, ":fullscreen ")
        assert v._cmd["phase"] == "verb" and v._cmd["query"] == "fullscreen"

    def test_leading_space_is_ignored(self, sized_view, qtbot):
        v = sized_view
        qtbot.keyClicks(v, ": ")
        assert v._cmd["phase"] == "verb" and v._cmd["query"] == ""

    def test_empty_layout_argument_shows_the_expected_format(self, main_window, qtbot):
        v = main_window.view
        qtbot.keyClicks(v, ":grid-layout ")
        main_window._update_status()
        lbl = main_window._status_label
        text = lbl._full_html if lbl._full_html is not None else lbl._full_plain
        assert "NxM" in text

    def test_format_hint_stays_while_the_layout_is_incomplete(self, main_window, qtbot):
        v = main_window.view
        qtbot.keyClicks(v, ":grid-layout 2x")
        main_window._update_status()
        lbl = main_window._status_label
        text = lbl._full_html if lbl._full_html is not None else lbl._full_plain
        assert "NxM" in text


class TestCandidateWindow:
    """A long candidate list scrolls with the cursor instead of being cut off at the end."""

    NAMES = [f"command-{i:02d}" for i in range(40)]

    def test_a_list_that_fits_is_shown_whole(self):
        from juxt.viewer import _candidate_html

        assert "…" not in _candidate_html(self.NAMES[:3], 1, room=1000)
        assert _candidate_html(self.NAMES[:3], 1) == _candidate_html(self.NAMES[:3], 1, room=None)

    def test_the_cursor_is_always_in_view(self):
        from juxt.viewer import _candidate_html

        for cursor in (0, 1, 17, 38, 39):
            html = _candidate_html(self.NAMES, cursor, room=60)
            assert f"[command-{cursor:02d}]" in html, cursor

    def test_the_end_of_the_list_is_reachable(self):
        from juxt.viewer import _candidate_html

        html = _candidate_html(self.NAMES, 39, room=60)
        assert "[command-39]" in html and html.startswith("…") and not html.endswith("…")

    def test_the_start_has_no_marker_in_front_and_the_middle_has_both(self):
        from juxt.viewer import _candidate_html

        first = _candidate_html(self.NAMES, 0, room=60)
        assert not first.startswith("…") and first.endswith("…")
        middle = _candidate_html(self.NAMES, 20, room=60)
        assert middle.startswith("…") and middle.endswith("…")

    def test_the_window_fits_the_room(self):
        from juxt.viewer import _candidate_window

        widths = [len(n) for n in self.NAMES]
        for cursor in range(len(widths)):
            a, b = _candidate_window(widths, cursor, 60, 2, 1)
            used = sum(widths[a:b]) + 2 * (b - a - 1) + 3 * ((a > 0) + (b < len(widths)))
            assert a <= cursor < b and used <= 60, cursor

    def test_a_candidate_wider_than_the_room_is_still_shown(self):
        from juxt.viewer import _candidate_window

        assert _candidate_window([50, 50, 50], 1, 10, 2, 1) == (1, 2)

    def test_no_candidates(self):
        from juxt.viewer import _candidate_html

        assert _candidate_html([], 0, room=10) == ""

    def test_the_status_bar_shows_the_cursor_at_the_end_of_all_commands(self, main_window, qtbot):
        v = main_window.view
        main_window.resize(700, 400)
        main_window.show()
        qtbot.waitExposed(main_window)
        qtbot.keyClicks(v, ":")
        candidates = v._cmd_candidates()
        for _ in range(len(candidates)):                      # the cursor starts on no candidate
            qtbot.keyClick(v, Qt.Key.Key_Right)
        main_window._update_status()
        lbl = main_window._status_label
        plain = lbl._full_plain
        assert f"[{candidates[-1]}]" in plain and plain.count("…") >= 1
        assert lbl._full_html is not None and lbl.fontMetrics().horizontalAdvance(plain) <= lbl.width()
        v._cmd = None                                             # leave no open prompt behind

    def test_the_cursor_stays_in_view_all_the_way(self, main_window, qtbot):
        v = main_window.view
        main_window.resize(700, 400)
        qtbot.keyClicks(v, ":")
        candidates = v._cmd_candidates()
        for i in range(len(candidates)):
            qtbot.keyClick(v, Qt.Key.Key_Right)
            main_window._update_status()
            assert f"[{candidates[i]}]" in main_window._status_label._full_plain, i
        v._cmd = None                                             # leave no open prompt behind


class TestCommandNamesSkipHyphens:
    def test_fuzzy_matches_across_the_hyphen(self):
        from juxt.fuzzy import fuzzy_filter
        from juxt.viewer import _COMMANDS

        assert fuzzy_filter("gridl", _COMMANDS)[0] == "grid-layout"
        assert fuzzy_filter("fith", _COMMANDS)[0] == "fit-height"

    def test_strict_prefix_matches_across_the_hyphen(self):
        from juxt.fuzzy import prefix_filter
        from juxt.viewer import _COMMANDS

        assert prefix_filter("gridl", _COMMANDS) == ["grid-layout"]

    def test_gridl_reaches_grid_layout_with_either_matcher(self, sized_view):
        v = sized_view
        for fuzzy in (True, False):
            v._seek_fuzzy = fuzzy
            v._cmd = {"phase": "verb", "query": "gridl", "cursor": 0}
            assert v._cmd_candidates()[0] == "grid-layout"


class TestVersionCommand:
    def test_flashes_the_installed_version(self, sized_view):
        import juxt

        v = sized_view
        v._cmd_execute("version")
        assert v._flash_msg == f"juxt {juxt.__version__}"

    def test_typed_through_the_prompt(self, sized_view, qtbot):
        import juxt

        v = sized_view
        qtbot.keyClicks(v, ":version")
        qtbot.keyClick(v, Qt.Key.Key_Return)
        assert v._flash_msg == f"juxt {juxt.__version__}"
        assert v._cmd is None

    def test_is_a_listed_command_with_help(self, sized_view):
        from juxt.viewer import _COMMAND_HELP, _COMMANDS

        assert "version" in _COMMANDS and "version" in _COMMAND_HELP
        v = sized_view
        v._cmd = {"phase": "verb", "query": "vers", "cursor": 0}
        assert v._cmd_candidates() == ["version"]


class TestFitOff:
    def test_fit_off_keeps_the_current_zoom(self, sized_view):
        v = sized_view
        v.fit_image()
        scale = v.transform().m11()
        v.fit_off()
        assert v._fit is None
        assert v.transform().m11() == scale

    def test_fit_off_survives_a_resize(self, sized_view):
        v = sized_view
        v.fit_image()
        v.fit_off()
        scale = v.transform().m11()
        v.resize(500, 400)
        assert v.transform().m11() == scale

    def test_fit_keeps_following_resizes_until_turned_off(self, sized_view):
        v = sized_view
        v.fit_image()
        v.resize(500, 400)
        assert v.transform().m11() == pytest.approx(_fitted_scale(v), rel=0.02)

    def test_command_turns_it_off(self, sized_view):
        v = sized_view
        v.fit_image()
        v._cmd_execute("fit-off")
        assert v._fit is None
        assert v._flash_msg == "fit off"

    def test_typed_through_the_prompt(self, sized_view, qtbot):
        """Keys, not _cmd_execute(): the prompt is where a command can be lost."""
        v = sized_view
        v.fit_image()
        qtbot.keyClicks(v, ":fit-off")
        qtbot.keyClick(v, Qt.Key.Key_Return)
        assert v._fit is None
        assert v._cmd is None

    def test_fit_turns_it_back_on(self, sized_view):
        v = sized_view
        v.fit_off()
        v._cmd_execute("fit")
        assert v._fit == "image"

    def test_fit_off_is_a_listed_command(self, sized_view):
        from juxt.viewer import _COMMANDS

        assert "fit-off" in _COMMANDS
        v = sized_view
        v._cmd = {"phase": "verb", "query": "fit-o", "cursor": 0}
        assert v._cmd_candidates()[0] == "fit-off"

    def test_fit_off_reaches_every_grid_cell(self, sized_view):
        v = sized_view
        v._enter_grid(0, None, (1, 2))
        v._grid_widget.fit_image()
        assert all(c._fit == "image" for c in v._grid_widget._cells)
        v._cmd_execute("fit-off")
        assert all(c._fit is None for c in v._grid_widget._cells)


# ---------------------------------------------------------------------------
# Window title
# ---------------------------------------------------------------------------

_HOME = "/home/cmoldenh"
_LONG_TEMPLATE = (_HOME + "/shares/exchange/staff/cmoldenh/work/organic_soils/sm_vs_e5l/"
                  "{filter}/{length}/{season}/{plot}.png")
# One directory more than fits the title cap once the home directory is a "~".
_OVERLONG_TEMPLATE = _LONG_TEMPLATE.replace("/work/", "/work/projects/2026/")


def _title_config(template, remote=None, **axes):
    from juxt.config import Config

    axes = axes or {"plot": ["stats", "soc_violin"]}
    return Config(template=template, axes=axes, keys={}, remote=remote)


class TestWindowTitle:
    PREFIX = "juxt | "

    def _title(self, template="/data/a/{plot}.png", **kw):
        from juxt.viewer import _window_title

        kw.setdefault("home", _HOME)
        return _window_title(_title_config(template), **kw)

    def test_short_template_is_shown_whole(self):
        assert self._title("/data/a/{plot}.png") == "juxt | /data/a/{plot}.png"

    def test_home_directory_becomes_a_tilde(self):
        assert self._title(_HOME + "/work/{plot}.png") == "juxt | ~/work/{plot}.png"

    def test_a_sibling_of_the_home_directory_is_not_collapsed(self):
        assert self._title(_HOME + "x/work/{plot}.png") == "juxt | " + _HOME + "x/work/{plot}.png"

    def test_windows_home_is_collapsed_too(self):
        from juxt.viewer import _collapse_home

        assert _collapse_home("C:\\Users\\me\\work\\{plot}.png", "C:\\Users\\me") == "~\\work\\{plot}.png"

    def test_session_name_replaces_everything(self):
        assert self._title(_LONG_TEMPLATE, session_name="soc run", pinned=["plot"]) == "juxt | soc run"

    def test_a_template_that_just_fits_is_not_cut(self):
        assert self._title(_LONG_TEMPLATE).startswith("juxt | ~/shares/")

    def test_long_template_keeps_its_end_and_marks_the_cut(self):
        title = self._title(_OVERLONG_TEMPLATE)
        assert title.startswith("juxt | …/")
        assert title.endswith("/{season}/{plot}.png")

    def test_the_first_component_shown_after_a_cut_is_whole(self):
        title = self._title(_OVERLONG_TEMPLATE)
        assert title.startswith("juxt | …/"), "nothing was cut"
        shown = title[len(self.PREFIX) + 2:]               # after "…/"
        assert "/" + shown in _OVERLONG_TEMPLATE

    @pytest.mark.parametrize("depth", range(1, 40))
    def test_text_after_the_prefix_never_passes_the_cap(self, depth):
        from juxt.viewer import _TITLE_MAX

        template = "/" + "/".join(f"dir{i:02d}" for i in range(depth)) + "/{plot}.png"
        title = self._title(template, pinned=["plot"])
        assert len(title) - len(self.PREFIX) <= _TITLE_MAX
        assert "{plot}.png" in title

    def test_your_command(self):
        title = self._title(_LONG_TEMPLATE, pinned=["plot"])
        assert title == ("juxt | …/work/organic_soils/sm_vs_e5l/"
                         "{filter}/{length}/{season}/{plot}.png [plot: stats, soc_violin]")

    def test_pins_are_not_shown_unless_asked_for(self):
        assert "[" not in self._title()

    def test_pins_show_the_values_the_axis_holds_now(self):
        from juxt.viewer import _window_title

        cfg = _title_config("/data/{plot}.png", plot=["a", "b", "c"])
        assert _window_title(cfg, pinned=["plot"], home="/h") == "juxt | /data/{plot}.png [plot: a, b, c]"
        cfg.axes["plot"] = ["a"]                            # e.g. after a reload
        assert _window_title(cfg, pinned=["plot"], home="/h") == "juxt | /data/{plot}.png [plot: a]"

    def test_a_pinned_axis_that_is_gone_is_left_out(self):
        assert "[" not in self._title(pinned=["season"])

    def test_several_pinned_axes_are_joined(self):
        from juxt.viewer import _window_title

        cfg = _title_config("/d/{a}/{b}.png", a=["x"], b=["y", "z"])
        assert _window_title(cfg, pinned=["a", "b"], home="/h").endswith("[a: x; b: y, z]")

    def test_a_long_pin_list_is_cut_and_the_path_survives(self):
        from juxt.viewer import _TITLE_MAX, _TITLE_PINS_MAX, _window_title

        cfg = _title_config(_LONG_TEMPLATE, plot=[f"value_{i}" for i in range(30)])
        title = _window_title(cfg, pinned=["plot"], home=_HOME)
        suffix = title[title.index("[plot"):]
        assert len(suffix) <= _TITLE_PINS_MAX + 2
        assert suffix.endswith("…]")
        assert title.endswith("…]") and "{plot}.png" in title
        assert len(title) - len(self.PREFIX) <= _TITLE_MAX

    def test_remote_host_leads_and_counts_towards_the_cap(self):
        from juxt.config import RemoteConfig
        from juxt.viewer import _TITLE_MAX, _window_title

        cfg = _title_config(_LONG_TEMPLATE, remote=RemoteConfig(host="hpc.example.org"))
        title = _window_title(cfg, home=_HOME)
        assert title.startswith("juxt | hpc.example.org: ")
        assert len(title) - len(self.PREFIX) <= _TITLE_MAX

    def test_remote_path_keeps_its_home_prefix(self):
        """The remote home is unknown, so only a local template collapses to ~."""
        from juxt.config import RemoteConfig
        from juxt.viewer import _window_title

        cfg = _title_config(_HOME + "/{plot}.png", remote=RemoteConfig(host="hpc"))
        assert _window_title(cfg, home=_HOME) == "juxt | hpc: " + _HOME + "/{plot}.png"


class TestElidePath:
    def test_fits_is_returned_unchanged(self):
        from juxt.viewer import _elide_path

        assert _elide_path("/a/b/c.png", 10) == "/a/b/c.png"

    def test_cut_starts_at_a_separator(self):
        from juxt.viewer import _elide_path

        out = _elide_path("/aaa/bbb/ccc/ddd.png", 14)
        assert out == "…/ccc/ddd.png"
        assert len(out) <= 14

    def test_a_cut_that_falls_between_components_keeps_the_whole_one(self):
        from juxt.viewer import _elide_path

        assert _elide_path("xx/yyyy/zzzz", 11) == "…/yyyy/zzzz"

    def test_one_component_longer_than_the_room_is_cut_inside(self):
        from juxt.viewer import _elide_path

        out = _elide_path("a" * 50, 10)
        assert out == "…" + "a" * 9

    def test_backslash_separators_work_too(self):
        from juxt.viewer import _elide_path

        path = "C:\\aaa\\bbb\\ccc.png"
        assert _elide_path(path, 12) == "…/ccc.png"          # "bbb" no longer fits
        assert _elide_path(path, 13) == "…/bbb\\ccc.png"      # a cut between components


class TestWindowTitleOnTheWindow:
    def _window(self, config, pixmaps, qtbot, **kw):
        from juxt.viewer import MainWindow

        w = MainWindow(config, pixmaps, watch=False, **kw)
        qtbot.addWidget(w)
        return w

    def test_pinned_axes_appear_in_the_title(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, pinned_axes=["sensor"])
        assert w.windowTitle().endswith("[sensor: A, B]")

    def test_title_follows_the_config_after_a_reload(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, pinned_axes=["sensor"])
        w.view.config.axes["sensor"] = ["A"]
        w.view.config_changed.emit()
        assert w.windowTitle().endswith("[sensor: A]")

    def test_no_pins_no_suffix(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot)
        assert "[" not in w.windowTitle()

    def test_name_flag_still_wins(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, session_name="mine", pinned_axes=["sensor"])
        assert w.windowTitle() == "juxt | mine"


# ---------------------------------------------------------------------------
# Info sidebar: row packing, truncation and expandable axes
# ---------------------------------------------------------------------------

@pytest.fixture
def packed_view(qtbot):
    """Axes whose inline values need several rows at sidebar widths: eleven
    short values, plus a few mid-sized ones (under the one-per-row
    threshold, so they stay inline)."""
    from itertools import product as _product

    from juxt.config import Config, _auto_keys
    from juxt.viewer import ImageView
    from PySide6.QtGui import QColor, QPixmap

    axes = {
        "sensor": ["ASCAT", "SMAP", "SMOS", "AMSR2", "SMMR", "SSMI", "TMI", "WindSat",
                   "ERS", "MetOp", "CCI"],
        "date": ["2024-03-15", "2024-03-16", "2024-03-17", "2024-03-18"],
    }
    config = Config(template="fake/{sensor}_{date}.png", axes=axes, keys=_auto_keys(axes))
    pixmaps = {}
    for i, j in _product(range(len(axes["sensor"])), range(len(axes["date"]))):
        pm = QPixmap(10, 10)
        pm.fill(QColor(10, 10, 10))
        pixmaps[(i, j)] = pm
    v = ImageView(config, pixmaps)
    qtbot.addWidget(v)
    return v


def _value_lines(panel, view):
    """Yield (href, start line top, last char line top) for every value link,
    so a test can tell whether a value sits on one visual line."""
    for i, vals in enumerate(view.axis_values):
        for j in range(len(vals)):
            span = panel._fragment_span_for_href(f"juxt:value/{i}/{j}")
            assert span is not None
            start, end = span
            first = QTextCursor(panel.document())
            first.setPosition(start)
            last = QTextCursor(panel.document())
            last.setPosition(max(start, end - 1))
            yield (f"juxt:value/{i}/{j}",
                   panel.cursorRect(first).top(), panel.cursorRect(last).top())


class TestInfoPanelRows:
    def _panel(self, view, qtbot, width):
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.resize(width, 400)
        panel.show()
        qtbot.waitExposed(panel)
        panel.refresh(view)
        return panel

    @pytest.mark.parametrize("width", [150, 180, 220, 260, 301, 333, 400, 517])
    def test_no_value_is_broken_across_lines(self, packed_view, qtbot, width):
        panel = self._panel(packed_view, qtbot, width)
        for href, first_top, last_top in _value_lines(panel, packed_view):
            assert first_top == last_top, f"{href} is split across lines at width {width}"

    def test_values_wrap_between_rows_not_inside_values(self, packed_view, qtbot):
        narrow = self._panel(packed_view, qtbot, 200)
        wide = self._panel(packed_view, qtbot, 600)
        # The narrow panel needs more rows for the same values.
        assert narrow.toHtml().count("<br") > wide.toHtml().count("<br")

    def test_packing_is_stable_when_the_scrollbar_appears(self, packed_view, qtbot):
        """Rows are laid out for the width in force; a scrollbar showing up
        under that layout narrows it, and the values must still not break."""
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.resize(170, 120)      # short enough that the document needs a scrollbar
        panel.show()
        qtbot.waitExposed(panel)
        panel.refresh(packed_view)
        assert panel.verticalScrollBar().maximum() > 0
        for href, first_top, last_top in _value_lines(panel, packed_view):
            assert first_top == last_top, href

    def test_value_wider_than_a_row_is_truncated_not_broken(self, value_list_view, qtbot):
        # "x" * 25 is over the threshold, so it is listed one per row, at a
        # width where 25 characters cannot fit.
        panel = self._panel(value_list_view, qtbot, 150)
        start, end = panel._fragment_span_for_href("juxt:value/2/0")
        cursor = QTextCursor(panel.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        shown = cursor.selectedText()
        assert shown.endswith("…")
        assert len(shown) < 25
        for href, first_top, last_top in _value_lines(panel, value_list_view):
            assert first_top == last_top, href

    @staticmethod
    def _hover(panel, href, monkeypatch):
        """Send the viewport a tooltip event over the link *href*; return the
        tooltip text the panel asked to show ("" when it asked for none).

        Qt's own tooltip state is not read back: on Windows hideText() fades
        out, so isVisible() and text() still report the previous tooltip.
        """
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QHelpEvent
        from PySide6.QtWidgets import QApplication

        shown: list[str] = []

        class _RecordingToolTip:
            @staticmethod
            def showText(_pos, text, _widget=None):
                shown.append(text)

            @staticmethod
            def hideText():
                shown.append("")

        monkeypatch.setattr("juxt.viewer.QToolTip", _RecordingToolTip)
        start, _end = panel._fragment_span_for_href(href)
        cursor = QTextCursor(panel.document())
        cursor.setPosition(start + 1)
        pos = panel.cursorRect(cursor).center()
        QApplication.sendEvent(
            panel.viewport(),
            QHelpEvent(QEvent.Type.ToolTip, pos, panel.viewport().mapToGlobal(pos)),
        )
        assert shown, "the panel did not answer the tooltip event"
        return shown[-1]

    def test_truncated_value_shows_its_full_text_on_hover(self, value_list_view, qtbot, monkeypatch):
        panel = self._panel(value_list_view, qtbot, 150)
        assert self._hover(panel, "juxt:value/2/0", monkeypatch) == "x" * 25

    def test_value_that_fits_has_no_tooltip(self, value_list_view, qtbot, monkeypatch):
        panel = self._panel(value_list_view, qtbot, 150)
        assert self._hover(panel, "juxt:value/2/1", monkeypatch) == ""      # "y"

    def test_tooltip_goes_away_when_the_panel_is_widened(self, value_list_view, qtbot, monkeypatch):
        panel = self._panel(value_list_view, qtbot, 150)
        panel.resize(600, 400)
        panel.refresh(value_list_view)
        assert self._hover(panel, "juxt:value/2/0", monkeypatch) == ""

    def test_value_that_fits_is_not_truncated(self, value_list_view, qtbot):
        panel = self._panel(value_list_view, qtbot, 600)
        start, end = panel._fragment_span_for_href("juxt:value/2/0")
        cursor = QTextCursor(panel.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        assert cursor.selectedText() == "x" * 25

    def test_truncated_value_is_still_clickable(self, value_list_view, qtbot):
        panel = self._panel(value_list_view, qtbot, 150)
        assert 'href="juxt:value/2/0"' in panel.toHtml()

    def test_highlight_delimiters_count_towards_the_row_width(self, value_list_view, qtbot):
        from juxt.settings import parse_highlight

        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.set_highlight(parse_highlight("bold #f80:<<<{}>>>"))
        panel.resize(150, 400)
        panel.show()
        qtbot.waitExposed(panel)
        panel.refresh(value_list_view)
        for href, first_top, last_top in _value_lines(panel, value_list_view):
            assert first_top == last_top, href


class TestPackRows:
    def test_fills_a_row_before_starting_the_next(self):
        from juxt.viewer import _pack_rows

        assert _pack_rows([10, 10, 10, 10], sep_w=2, limit=26) == [[0, 1], [2, 3]]

    def test_separator_width_counts(self):
        from juxt.viewer import _pack_rows

        # 10 + 10 fits in 20 only without a separator between them.
        assert _pack_rows([10, 10], sep_w=0, limit=20) == [[0, 1]]
        assert _pack_rows([10, 10], sep_w=2, limit=20) == [[0], [1]]

    def test_oversize_item_gets_its_own_row(self):
        from juxt.viewer import _pack_rows

        assert _pack_rows([5, 50, 5], sep_w=1, limit=20) == [[0], [1], [2]]

    def test_empty(self):
        from juxt.viewer import _pack_rows

        assert _pack_rows([], sep_w=1, limit=20) == []


class TestInfoPanelExpand:
    def _panel(self, view, qtbot, width=600):
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.resize(width, 400)
        panel.show()
        qtbot.waitExposed(panel)
        panel.refresh(view)
        return panel

    @staticmethod
    def _one_per_row(panel, axis, n):
        html = panel.toHtml()
        a = html.index(f'href="juxt:value/{axis}/0"')
        b = html.index(f'href="juxt:value/{axis}/{n - 1}"')
        return html[a:b].count("<br") >= n - 1

    def test_axis_href_roundtrip(self):
        from juxt.viewer import _axis_href, _parse_axis_href, _parse_value_href

        assert _parse_axis_href(_axis_href(3)) == 3
        assert _parse_axis_href("juxt:value/1/2") is None
        assert _parse_value_href(_axis_href(3)) is None

    def test_every_axis_header_is_a_link(self, packed_view, qtbot):
        html = self._panel(packed_view, qtbot).toHtml()
        for i in range(len(packed_view.axis_names)):
            assert f'href="juxt:axis/{i}"' in html

    def test_inline_axis_starts_collapsed(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        assert not self._one_per_row(panel, 0, 11)
        assert "▸ sensor" in panel.toPlainText()

    def test_toggle_expands_to_one_value_per_row(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        panel.toggle_axis(0)
        assert self._one_per_row(panel, 0, 11)
        assert "▾ sensor" in panel.toPlainText()

    def test_toggle_twice_restores_the_inline_layout(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        before = panel.toPlainText()
        panel.toggle_axis(0)
        panel.toggle_axis(0)
        assert panel.toPlainText() == before

    def test_toggle_leaves_other_axes_alone(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        panel.toggle_axis(0)
        assert not self._one_per_row(panel, 1, 4)

    def test_automatically_listed_axis_can_be_collapsed(self, value_list_view, qtbot):
        panel = self._panel(value_list_view, qtbot)
        assert self._one_per_row(panel, 1, 2)       # "has space" lists itself
        panel.toggle_axis(1)
        assert not self._one_per_row(panel, 1, 2)
        panel.toggle_axis(1)
        assert self._one_per_row(panel, 1, 2)

    def test_expansion_survives_navigation(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        panel.toggle_axis(0)
        packed_view._navigate(1, 1)
        panel.refresh(packed_view)
        assert self._one_per_row(panel, 0, 11)

    def test_returning_to_the_automatic_state_follows_the_threshold(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        panel.toggle_axis(0)
        panel.toggle_axis(0)
        assert "sensor" not in panel._expanded
        panel.set_value_list_style("  ", 3)    # now every "sensor" value is over the threshold
        panel.refresh(packed_view)
        assert self._one_per_row(panel, 0, 11)

    def test_expanded_values_are_still_links_that_navigate(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        panel.value_clicked.connect(packed_view.goto_value)
        panel.toggle_axis(0)
        panel.value_clicked.emit(0, 4)
        assert packed_view.pos[0] == 4

    def test_toggle_before_first_refresh_is_ignored(self, qtbot):
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.toggle_axis(0)        # nothing to toggle yet; must not raise

    def test_toggle_out_of_range_is_ignored(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        before = panel.toPlainText()
        panel.toggle_axis(99)
        assert panel.toPlainText() == before

    def test_clicking_a_header_toggles_it(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        span = panel._fragment_span_for_href("juxt:axis/0")
        cursor = QTextCursor(panel.document())
        cursor.setPosition(span[0] + 2)
        pos = panel.cursorRect(cursor).center()
        qtbot.mouseClick(panel.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        assert self._one_per_row(panel, 0, 11)

    def test_dragging_across_a_header_selects_instead_of_toggling(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        span = panel._fragment_span_for_href("juxt:axis/0")
        cursor = QTextCursor(panel.document())
        cursor.setPosition(span[0] + 2)
        start = panel.cursorRect(cursor).center()
        cursor.setPosition(span[1])
        end = panel.cursorRect(cursor).center()
        qtbot.mousePress(panel.viewport(), Qt.MouseButton.LeftButton, pos=start)
        qtbot.mouseMove(panel.viewport(), end)
        qtbot.mouseRelease(panel.viewport(), Qt.MouseButton.LeftButton, pos=end)
        assert not self._one_per_row(panel, 0, 11)
        assert panel.textCursor().hasSelection()

    def _path_point(self, panel):
        span = panel._fragment_span_for_href("juxt:path")
        cursor = QTextCursor(panel.document())
        cursor.setPosition(span[0] + 2)
        return panel.cursorRect(cursor).center(), span

    def test_path_is_a_link(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        assert panel._fragment_span_for_href("juxt:path") is not None

    def test_clicking_the_path_copies_it(self, packed_view, qtbot):
        from PySide6.QtWidgets import QApplication

        panel = self._panel(packed_view, qtbot)
        panel.path_clicked.connect(packed_view.copy_path)
        QApplication.clipboard().setText("")
        pos, _span = self._path_point(panel)
        qtbot.mouseClick(panel.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        path = packed_view._key_to_path(packed_view._key())
        assert QApplication.clipboard().text() == path

    def test_dragging_across_the_path_selects_instead_of_copying(self, packed_view, qtbot):
        panel = self._panel(packed_view, qtbot)
        clicks = []
        panel.path_clicked.connect(lambda: clicks.append(1))
        start, span = self._path_point(panel)
        cursor = QTextCursor(panel.document())
        cursor.setPosition(span[1] - 1)
        end = panel.cursorRect(cursor).center()
        qtbot.mousePress(panel.viewport(), Qt.MouseButton.LeftButton, pos=start)
        qtbot.mouseMove(panel.viewport(), end)
        qtbot.mouseRelease(panel.viewport(), Qt.MouseButton.LeftButton, pos=end)
        assert not clicks
        assert panel.textCursor().hasSelection()

    def test_toggle_does_not_chase_the_navigation_target(self, scrollable_view, qtbot):
        """A toggle is not a navigation: a leftover scroll-to target from the
        last key press must not yank the sidebar away from the header."""
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.resize(250, 300)
        panel.show()
        qtbot.waitExposed(panel)
        panel.refresh(scrollable_view)
        sb = panel.verticalScrollBar()
        sb.setValue(sb.maximum())
        bottom = sb.value()
        scrollable_view.pos = [0, 0]
        scrollable_view._sidebar_target = (1, 0)     # stale: first date value, far above
        panel.toggle_axis(0)
        assert sb.value() == bottom


def _anchor_colours(panel) -> dict[str, str]:
    """Map every anchor href in the panel document to its rendered colour."""
    colours: dict[str, str] = {}
    block = panel.document().begin()
    while block.isValid():
        it = block.begin()
        while not it.atEnd():
            fmt = it.fragment().charFormat()
            if fmt.isAnchor() and fmt.anchorHref():
                colours[fmt.anchorHref()] = fmt.foreground().color().name()
            it += 1
        block = block.next()
    return colours


# ---------------------------------------------------------------------------
# Info sidebar: scroll position on refresh
# ---------------------------------------------------------------------------

@pytest.fixture
def scrollable_view(qtbot):
    """ImageView with an axis long enough to need a sidebar scrollbar at
    typical panel sizes."""
    from itertools import product as _product

    from juxt.config import Config, _auto_keys
    from juxt.viewer import ImageView
    from PySide6.QtGui import QColor, QPixmap

    # Long enough (>20 chars) to switch the date axis to one-value-per-line
    # rendering, so each value gets a distinct, predictable line position --
    # short values pack into one wrapped inline block instead.
    axes = {"sensor": ["A", "B"], "date": [f"date_value_number_{i:03d}" for i in range(60)]}
    config = Config(template="fake/{sensor}_{date}.png", axes=axes, keys=_auto_keys(axes))
    pixmaps = {}
    for i, j in _product(range(2), range(60)):
        pm = QPixmap(10, 10)
        pm.fill(QColor(10, 10, 10))
        pixmaps[(i, j)] = pm

    v = ImageView(config, pixmaps)
    qtbot.addWidget(v)
    return v


class TestInfoPanelScroll:
    def _panel(self, view, qtbot, width=250, height=300):
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.resize(width, height)
        panel.show()
        qtbot.waitExposed(panel)
        panel.refresh(view)
        return panel

    def test_repeated_refresh_does_not_duplicate_content(self, scrollable_view, qtbot):
        """Regression: setHtml() growing the document past the point where
        a scrollbar is needed can trigger a synchronous resizeEvent() that
        reenters refresh() while the outer call is still building the
        document, corrupting it into two copies of the content."""
        panel = self._panel(scrollable_view, qtbot)
        first = panel.toPlainText()
        panel.refresh(scrollable_view)
        assert panel.toPlainText() == first

    def test_plain_refresh_preserves_scroll_position(self, scrollable_view, qtbot):
        panel = self._panel(scrollable_view, qtbot)
        sb = panel.verticalScrollBar()
        assert sb.maximum() > 0, "test needs content tall enough to scroll"
        sb.setValue(sb.maximum())
        bottom = sb.value()

        scrollable_view.pos = [0, 5]
        scrollable_view._sidebar_target = None
        panel.refresh(scrollable_view)
        assert sb.value() == bottom

    def test_forced_target_already_visible_does_not_move(self, scrollable_view, qtbot):
        panel = self._panel(scrollable_view, qtbot)
        sb = panel.verticalScrollBar()
        sb.setValue(sb.maximum())
        bottom = sb.value()

        # One step from the second-to-last to the last date value, while
        # already scrolled to the bottom: both are near the end, so the
        # target is already visible and the scroll position must not move.
        scrollable_view.pos = [0, 59]
        scrollable_view._sidebar_target = (1, 59)
        panel.refresh(scrollable_view)
        assert sb.value() == bottom

    def test_forced_target_out_of_view_scrolls_to_reveal_it(self, scrollable_view, qtbot):
        panel = self._panel(scrollable_view, qtbot)
        sb = panel.verticalScrollBar()
        sb.setValue(sb.maximum())
        bottom = sb.value()

        # Jump to the first date value while scrolled to the bottom.
        scrollable_view.pos = [0, 0]
        scrollable_view._sidebar_target = (1, 0)
        panel.refresh(scrollable_view)
        assert sb.value() < bottom

    def test_stale_target_not_matching_pos_is_ignored(self, scrollable_view, qtbot):
        """_sidebar_target is only honoured when it still matches pos --
        guards a stale target from an earlier navigation against surviving
        into an unrelated refresh."""
        panel = self._panel(scrollable_view, qtbot)
        sb = panel.verticalScrollBar()
        sb.setValue(sb.maximum())
        bottom = sb.value()

        scrollable_view.pos = [0, 3]
        scrollable_view._sidebar_target = (1, 0)  # doesn't match pos[1] == 3
        panel.refresh(scrollable_view)
        assert sb.value() == bottom


# ---------------------------------------------------------------------------
# :pattern — placeholder-aware Tab completion
# ---------------------------------------------------------------------------

class TestPatternCompletion:
    @staticmethod
    def _open(view, query: str, caret: int | None = None):
        """Put the view in `:pattern <query>` with the caret at *caret*."""
        view._cmd = {
            "phase": "arg", "verb": "pattern", "query": query,
            "cursor": 0, "caret": len(query) if caret is None else caret,
        }

    def test_tab_key_triggers_completion(self, image_view, nested_plot_dir):
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QKeyEvent

        base = nested_plot_dir.as_posix()
        self._open(image_view, f"{base}/A/A")
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Tab,
                          Qt.KeyboardModifier.NoModifier)
        assert image_view._cmd_handle_key(event) is True
        assert image_view._cmd["query"] == f"{base}/A/AM/"

    def test_completes_below_a_placeholder(self, image_view, nested_plot_dir):
        base = nested_plot_dir.as_posix()
        self._open(image_view, f"{base}/{{sensor}}/A")
        image_view._complete_path()
        assert image_view._cmd["query"] == f"{base}/{{sensor}}/AM/"
        assert image_view._cmd["caret"] == len(image_view._cmd["query"])

    def test_ambiguous_completion_fills_the_hint_list(self, image_view, nested_plot_dir):
        base = nested_plot_dir.as_posix()
        self._open(image_view, f"{base}/{{sensor}}/{{overpass}}/")
        image_view._complete_path()
        assert image_view._tab_matches == ["d1.png", "d2.png"]

    def test_closing_a_level_clears_the_hint_list(self, image_view, nested_plot_dir):
        # Tab on a trailing placeholder adds the separator; the values it
        # stands for must not stay on offer as if a choice remained.
        base = nested_plot_dir.as_posix()
        self._open(image_view, f"{base}/{{sensor}}/{{overpass}}")
        image_view._complete_path()
        assert image_view._cmd["query"] == f"{base}/{{sensor}}/{{overpass}}/"
        assert image_view._tab_matches == []
        # The next Tab descends and lists the level below.
        image_view._complete_path()
        assert image_view._tab_matches == ["d1.png", "d2.png"]

    def test_completes_an_axis_name(self, image_view):
        self._open(image_view, "plots/{s")
        image_view._complete_path()
        assert image_view._cmd["query"] == "plots/{sensor}"

    def test_open_brace_lists_axis_names(self, image_view):
        self._open(image_view, "plots/{")
        image_view._complete_path()
        assert image_view._tab_matches == ["{sensor}", "{date}"]

    def test_text_after_the_caret_is_preserved(self, image_view, nested_plot_dir):
        base = nested_plot_dir.as_posix()
        query = f"{base}/{{sensor}}/A{{date}}.png"
        self._open(image_view, query, caret=len(f"{base}/{{sensor}}/A"))
        image_view._complete_path()
        assert image_view._cmd["query"] == f"{base}/{{sensor}}/AM/{{date}}.png"
        assert image_view._cmd["caret"] == len(f"{base}/{{sensor}}/AM/")

    def test_no_match_leaves_the_query_alone(self, image_view, nested_plot_dir):
        query = f"{nested_plot_dir.as_posix()}/{{sensor}}/ZZ"
        self._open(image_view, query)
        image_view._complete_path()
        assert image_view._cmd["query"] == query
        assert image_view._tab_matches == []


# ---------------------------------------------------------------------------
# Status bar: candidate highlighting & placeholder colouring
# ---------------------------------------------------------------------------

@pytest.fixture
def main_window(viewer_config, mini_pixmaps, qtbot):
    """MainWindow wired to the shared 2x2 test config."""
    from juxt.viewer import MainWindow

    w = MainWindow(viewer_config, mini_pixmaps, watch=False)
    qtbot.addWidget(w)
    w.resize(1400, 800)
    return w


class TestStatusCandidateHighlight:
    def _status(self, main_window) -> str:
        main_window._update_status()
        lbl = main_window._status_label
        return lbl._full_html if lbl._full_html is not None else lbl._full_plain

    def test_candidate_html_highlights_cursor(self):
        from juxt.viewer import _HL_DEFAULT_CANDIDATES, _candidate_html

        html = _candidate_html(["alpha", "beta"], 1)
        assert f'color:{_theme.current().accent}' in html
        assert ">[beta]</span>" in html
        assert "[alpha]" not in html

    def test_candidate_html_honours_custom_format(self):
        from juxt.settings import parse_highlight
        from juxt.viewer import _candidate_html

        hl = parse_highlight("bold red:» {} «")
        html = _candidate_html(["alpha", "beta"], 0, hl)
        assert "color:red" in html and "font-weight:bold" in html
        assert "»&nbsp;alpha&nbsp;«" in html

    def test_candidate_html_raw_template(self):
        from juxt.settings import parse_highlight
        from juxt.viewer import _candidate_html

        hl = parse_highlight('html:<span style="background:#334">[{}]</span>')
        html = _candidate_html(["alpha"], 0, hl)
        assert html == '<span style="background:#334">[alpha]</span>'

    def test_candidate_html_without_cursor(self):
        from juxt.viewer import _candidate_html

        html = _candidate_html(["alpha", "beta"], -1)
        assert html == "alpha&nbsp;&nbsp;beta"

    def test_seek_candidates_use_highlight_colour(self, main_window):
        from juxt.viewer import _HL_DEFAULT_CANDIDATES

        main_window.view._sel = {
            "phase": "value", "query": "", "axis_idx": 0, "cursor": 1,
        }
        status = self._status(main_window)
        vals = main_window.view.axis_values[0]
        colour = _theme.current().accent
        assert f'color:{colour}' in status
        assert f">[{vals[1]}]</span>" in status
        assert f"[{vals[0]}]" not in status

    def test_configured_candidate_format_is_used(self, main_window):
        from juxt.settings import parse_highlight

        main_window._hl_candidates = parse_highlight("#0f0:<{}>")
        main_window.view._sel = {
            "phase": "value", "query": "", "axis_idx": 0, "cursor": 0,
        }
        status = self._status(main_window)
        vals = main_window.view.axis_values[0]
        assert "color:#0f0" in status
        assert f"&lt;{vals[0]}&gt;" in status

    def test_command_candidates_use_highlight_colour(self, main_window):
        from juxt.viewer import _HL_DEFAULT_CANDIDATES

        main_window.view._cmd = {"phase": "verb", "query": "fit", "cursor": 0}
        status = self._status(main_window)
        assert f'color:{_theme.current().accent}' in status
        assert ">[fit]</span>" in status

    def test_spaces_are_preserved_as_nbsp(self, main_window):
        main_window.view._sel = {
            "phase": "value", "query": "", "axis_idx": 0, "cursor": 0,
        }
        assert "&nbsp;" in self._status(main_window)

    def test_markup_characters_are_escaped(self, main_window):
        main_window.view._cmd = {
            "phase": "arg", "verb": "pattern", "query": "a<b>&c",
            "caret": 6, "cursor": -1,
        }
        status = self._status(main_window)
        assert "a&lt;b&gt;&amp;c" in status


class TestPlaceholderColouring:
    def test_pattern_placeholders_are_coloured(self, main_window):
        from juxt.complete import PLACEHOLDER_COLORS

        v = main_window.view
        TestPatternCompletion._open(v, "plots/{sensor}_{date}.png")
        main_window._update_status()
        html = main_window._status_label._full_html
        assert f'color:{PLACEHOLDER_COLORS[0]}">{{sensor}}' in html
        assert f'color:{PLACEHOLDER_COLORS[1]}">{{date}}' in html

    def test_argument_without_placeholders_reads_as_plain_text(self, main_window):
        v = main_window.view
        TestPatternCompletion._open(v, "plots/dir")
        main_window._update_status()
        shown = main_window._status_label._full_plain
        assert "&nbsp;" not in shown          # entities must not leak as text
        assert shown.replace("\xa0", " ") == ":pattern plots/dir▌"

    def test_markup_in_the_query_is_escaped(self, main_window):
        v = main_window.view
        TestPatternCompletion._open(v, "plots/<b>/{sensor}.png")
        main_window._update_status()
        assert "&lt;b&gt;" in main_window._status_label._full_html


# ---------------------------------------------------------------------------
# Grid panes — the layout caps how many cells exist; each pane holds its own
# value and the grid axis scrolls only the focused one
# ---------------------------------------------------------------------------

class TestGridPanes:
    @staticmethod
    def _view(qtbot, n_sensors=4):
        """ImageView over an axis with more values than a small grid can show."""
        from PySide6.QtGui import QColor, QPixmap
        from juxt.config import Config, _auto_keys
        from juxt.viewer import ImageView

        axes = {"sensor": [chr(ord("A") + i) for i in range(n_sensors)],
                "date": ["d1", "d2"]}
        cfg = Config(template="fake/{sensor}_{date}.png", axes=axes,
                     keys=_auto_keys(axes))
        pms = {}
        for i in range(n_sensors):
            for j in range(2):
                pm = QPixmap(80, 60)
                pm.fill(QColor(40 + i * 40, 40 + j * 40, 120))
                pms[(i, j)] = pm
        v = ImageView(cfg, pms)
        qtbot.addWidget(v)
        v.resize(800, 600)
        return v

    @staticmethod
    def _panes(v):
        """(labels per pane, focused label)."""
        vals = v.axis_values[v._grid_axis]
        labels = [vals[vi] for vi in v._grid_slots]
        return labels, vals[v._grid_slots[v._grid_focus]]

    @staticmethod
    def _candidates(v):
        vals = v.axis_values[v._grid_axis]
        return [vals[i] for i in v._grid_candidates()]

    # -- layout is a hard cap ------------------------------------------------

    def test_layout_caps_the_number_of_cells(self, qtbot):
        """A 2x1 layout over 3 values must not silently become a 3x1 grid."""
        v = self._view(qtbot, n_sensors=3)
        v._enter_grid(0, None, (2, 1))
        assert v._grid_widget.capacity() == 2
        assert v._grid_widget.layout().rowCount() == 2
        assert v._grid_widget.layout().columnCount() == 1

    def test_first_values_fill_the_panes(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        assert self._panes(v) == (["A", "B"], "A")

    # -- the axis scrolls the focused pane only ------------------------------

    def test_stepping_changes_only_the_focused_pane(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        v._navigate(0, +1)
        assert self._panes(v) == (["C", "B"], "C")     # B untouched
        assert v._grid_focus == 0                      # focus did not jump

    def test_stepping_skips_values_other_panes_hold(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))                 # panes A, B
        assert self._candidates(v) == ["A", "C", "D"]  # never B
        v._navigate(0, +1)
        v._navigate(0, +1)
        assert self._panes(v) == (["D", "B"], "D")
        v._navigate(0, +1)                             # wraps past B
        assert self._panes(v) == (["A", "B"], "A")

    def test_stepping_backwards_walks_the_same_ring(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        v._navigate(0, -1)
        assert self._panes(v) == (["D", "B"], "D")
        v._navigate(0, -1)
        assert self._panes(v) == (["C", "B"], "C")

    def test_axis_is_inert_when_every_value_is_on_screen(self, qtbot):
        """Nothing is off screen, so the focused pane has nowhere to scroll."""
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 2))
        assert self._candidates(v) == ["A"]
        v._navigate(0, +1)
        assert self._panes(v) == (["A", "B", "C", "D"], "A")

    def test_other_axes_still_move_every_pane(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        before = list(v._grid_slots)
        v._navigate(1, +1)                             # the date axis
        assert v.pos[1] == 1
        assert v._grid_slots == before                 # panes unchanged

    # -- focus ---------------------------------------------------------------

    def test_clicking_a_pane_takes_focus(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        v._grid_widget.focus_requested.emit(1)
        assert v._grid_focus == 1
        assert self._panes(v) == (["A", "B"], "B")

    def test_focus_follows_the_axis_position(self, qtbot):
        """pos on the grid axis names the focused pane's value, so the status
        bar and the next step both talk about the pane in hand."""
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        v._grid_widget.focus_requested.emit(1)
        assert v.pos[0] == v._grid_slots[1]

    def test_stepping_after_a_focus_change_moves_the_new_pane(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        v._grid_widget.focus_requested.emit(1)
        v._navigate(0, +1)
        assert self._panes(v) == (["A", "C"], "C")     # A untouched
        assert v._grid_focus == 1

    def test_exactly_one_cell_is_marked_focused(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        v._grid_widget.focus_requested.emit(1)
        assert [c._focused for c in v._grid_widget._cells] == [False, True]

    def test_clicking_the_focused_pane_is_a_no_op(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        v._navigate(0, +1)
        before = list(v._grid_slots)
        v._grid_widget.focus_requested.emit(0)
        assert v._grid_slots == before and v._grid_focus == 0

    def test_out_of_range_focus_is_ignored(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        v._grid_set_focus(9)
        assert v._grid_focus == 0

    # -- invariants ----------------------------------------------------------

    def test_panes_never_show_the_same_value_twice(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        for _ in range(6):
            v._navigate(0, +1)
            assert len(set(v._grid_slots)) == len(v._grid_slots)

    def test_picking_a_value_another_pane_holds_swaps_them(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))                 # panes A, B
        v.pos[0] = v._grid_slots[1]                    # pick B into pane 0
        v._refresh()
        assert self._panes(v) == (["B", "A"], "B")

    def test_cell_labels_track_their_pane(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, None, (2, 1))
        assert [c._label_text for c in v._grid_widget._cells] == ["A", "B"]
        v._navigate(0, +1)
        assert [c._label_text for c in v._grid_widget._cells] == ["C", "B"]

    # -- value subsets -------------------------------------------------------

    def test_filtered_values_are_the_only_ones_offered(self, qtbot):
        v = self._view(qtbot)
        v._enter_grid(0, [0, 2, 3], (2, 1))            # A, C, D -- B excluded
        assert self._panes(v) == (["A", "C"], "A")
        assert self._candidates(v) == ["A", "D"]       # never B; C is next door
        v._navigate(0, +1)
        assert self._panes(v) == (["D", "C"], "D")

    def test_entry_anchors_focus_on_a_pane(self, qtbot):
        """Entering with the axis parked on a filtered-out value must not leave
        the focus pointing at something no pane shows."""
        v = self._view(qtbot)
        v.pos[0] = 1                                   # B, which the filter drops
        v._enter_grid(0, [0, 2, 3], (2, 1))
        assert v.pos[0] == v._grid_slots[v._grid_focus]
        assert self._panes(v) == (["A", "C"], "A")

    def test_entry_keeps_the_current_value_focused_when_shown(self, qtbot):
        v = self._view(qtbot)
        v.pos[0] = 1                                   # B
        v._enter_grid(0, None, (2, 1))                 # panes A, B
        assert v._grid_focus == 1
        assert self._panes(v) == (["A", "B"], "B")


# ---------------------------------------------------------------------------
# Initial panel visibility (--info / --status-bar)
# ---------------------------------------------------------------------------

class TestInitialPanelVisibility:
    def _window(self, viewer_config, mini_pixmaps, qtbot, **kw):
        from juxt.viewer import MainWindow

        w = MainWindow(viewer_config, mini_pixmaps, watch=False, **kw)
        qtbot.addWidget(w)
        w.show()
        return w

    def test_defaults_keep_status_bar_and_hide_info(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot)
        assert w.statusBar().isVisible()
        assert not w._info_dock.isVisible()

    def test_show_info_opens_the_sidebar(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, show_info=True)
        assert w._info_dock.isVisible()

    def test_sidebar_is_populated_when_opened_at_startup(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, show_info=True)
        assert "sensor" in w._info_panel.toPlainText()

    def test_hidden_status_bar_at_startup(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, show_status_bar=False)
        assert not w.statusBar().isVisible()

    def test_hidden_status_bar_still_toggles_back_on(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, show_status_bar=False)
        w._toggle_status_bar()
        assert w.statusBar().isVisible()

    def test_open_sidebar_still_toggles_back_off(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, show_info=True)
        w._toggle_info_panel()
        assert not w._info_dock.isVisible()


# ---------------------------------------------------------------------------
# Right-click copy menu
# ---------------------------------------------------------------------------

class TestImageContextMenu:
    def _menu(self, view):
        """The menu itself — built without entering QMenu.exec's event loop."""
        return view.build_image_menu()

    def test_menu_offers_copy_and_reveal_actions(self, image_view):
        labels = [a.text() for a in self._menu(image_view).actions()]
        assert labels == ["Copy image &path", "Copy &image", "&Reveal in file manager"]

    def test_menu_shows_the_bound_shortcut(self, viewer_config, mini_pixmaps, qtbot):
        from juxt.viewer import ImageView

        v = ImageView(viewer_config, mini_pixmaps,
                      keybindings={"Ctrl+Shift+C": "copy-path"})
        qtbot.addWidget(v)
        act = self._menu(v).actions()[0]
        assert act.shortcut().toString() == "Ctrl+Shift+C"

    def test_unbound_action_shows_no_shortcut(self, viewer_config, mini_pixmaps, qtbot):
        from juxt.viewer import ImageView

        v = ImageView(viewer_config, mini_pixmaps, keybindings={})
        qtbot.addWidget(v)
        assert self._menu(v).actions()[0].shortcut().isEmpty()

    def test_rebinding_moves_the_shortcut_shown(self, viewer_config, mini_pixmaps, qtbot):
        from juxt.viewer import ImageView

        v = ImageView(viewer_config, mini_pixmaps,
                      keybindings={"Ctrl+Alt+P": "copy-path"})
        qtbot.addWidget(v)
        assert self._menu(v).actions()[0].shortcut().toString() == "Ctrl+Alt+P"

    def test_copy_path_action_puts_the_current_path_on_the_clipboard(self, image_view, qtbot):
        from PySide6.QtWidgets import QApplication

        qtbot.keyClick(image_view, Qt.Key.Key_Right)   # sensor -> B
        self._menu(image_view).actions()[0].trigger()
        assert QApplication.clipboard().text() == "fake/B_d1.png"

    def test_copy_path_follows_the_focused_grid_pane(self, image_view, qtbot):
        image_view._enter_grid(0, None, (1, 2))
        image_view._grid_set_focus(1)
        self._menu(image_view).actions()[0].trigger()
        from PySide6.QtWidgets import QApplication
        assert QApplication.clipboard().text() == "fake/B_d1.png"


class TestGridPaneFromTheKeyboard:
    """Switch the focused grid pane without the mouse (:grid-pane, Ctrl+Tab)."""

    @pytest.fixture
    def grid(self, image_view):
        image_view._enter_grid(0, None, (1, 2))                 # two panes: A and B
        return image_view

    def test_next_and_prev_wrap_round(self, grid):
        assert grid._grid_focus == 0
        grid._cmd_execute("grid-pane next")
        assert grid._grid_focus == 1 and "pane 2/2" in grid._flash_msg
        grid._cmd_execute("grid-pane next")
        assert grid._grid_focus == 0                              # wraps
        grid._cmd_execute("grid-pane prev")
        assert grid._grid_focus == 1

    def test_bare_command_is_next(self, grid):
        grid._cmd_execute("grid-pane")
        assert grid._grid_focus == 1

    def test_a_number_counts_from_one(self, grid):
        grid._cmd_execute("grid-pane 2")
        assert grid._grid_focus == 1
        grid._cmd_execute("grid-pane 1")
        assert grid._grid_focus == 0

    def test_a_bad_pane_is_reported(self, grid):
        for bad in ("0", "3", "left"):
            grid._cmd_execute(f"grid-pane {bad}")
            assert grid._grid_focus == 0 and "invalid pane" in grid._flash_msg

    def test_the_axis_position_follows_the_pane(self, grid):
        grid._cmd_execute("grid-pane 2")
        assert grid.pos[grid._grid_axis] == grid._grid_slots[1]

    def test_needs_a_grid(self, image_view):
        image_view._cmd_execute("grid-pane next")
        assert "needs a grid" in image_view._flash_msg

    @staticmethod
    def _press(view, key, mods):
        # straight to the handler: an earlier test's open prompt keeps an app-wide Tab filter alive
        from PySide6.QtCore import QEvent
        from PySide6.QtGui import QKeyEvent
        view.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, mods))

    def test_ctrl_tab_and_ctrl_shift_tab(self, grid):
        ctrl, shift = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
        self._press(grid, Qt.Key.Key_Tab, ctrl)
        assert grid._grid_focus == 1
        self._press(grid, Qt.Key.Key_Backtab, ctrl | shift)
        assert grid._grid_focus == 0
        self._press(grid, Qt.Key.Key_Tab, ctrl | shift)
        assert grid._grid_focus == 1                              # Shift on Tab goes back too (0 wraps to 1)

    def test_ctrl_tab_without_a_grid_does_nothing(self, image_view):
        before = list(image_view.pos)
        self._press(image_view, Qt.Key.Key_Tab, Qt.KeyboardModifier.ControlModifier)
        assert image_view.pos == before

    def test_a_plain_tab_does_not_switch_the_pane(self, grid):
        self._press(grid, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
        assert grid._grid_focus == 0

    def test_the_command_is_registered(self):
        from juxt.viewer import _BARE_ON_ENTER, _COMMAND_HELP, _COMMANDS
        assert "grid-pane" in _COMMANDS and "grid-pane" in _COMMAND_HELP and "grid-pane" in _BARE_ON_ENTER


class TestCopyPathShortcut:
    def test_default_binding_is_wired(self):
        from juxt.settings import _DEFAULT_KEYBINDINGS

        assert _DEFAULT_KEYBINDINGS["Ctrl+Shift+C"] == "copy-path"

    def test_chord_copies_the_path(self, viewer_config, mini_pixmaps, qtbot):
        from PySide6.QtWidgets import QApplication

        from juxt.viewer import ImageView

        v = ImageView(viewer_config, mini_pixmaps,
                      keybindings={"Ctrl+Shift+C": "copy-path"})
        qtbot.addWidget(v)
        QApplication.clipboard().setText("")
        qtbot.keyClick(v, Qt.Key.Key_C,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        assert QApplication.clipboard().text() == "fake/A_d1.png"


# ---------------------------------------------------------------------------
# Ctrl+C copies a sidebar text selection
# ---------------------------------------------------------------------------

class TestSidebarCopy:
    CTRL = Qt.KeyboardModifier.ControlModifier

    def _window(self, config, pixmaps, qtbot, **kw):
        from juxt.viewer import MainWindow

        w = MainWindow(config, pixmaps, watch=False, show_info=True, **kw)
        qtbot.addWidget(w)
        w.show()
        return w

    @staticmethod
    def _select(panel, text):
        """Select the first occurrence of *text* in *panel*, as a drag would."""
        cursor = panel.document().find(text)
        assert not cursor.isNull()
        panel.setTextCursor(cursor)

    @staticmethod
    def _clipboard():
        from PySide6.QtWidgets import QApplication

        return QApplication.clipboard()

    def test_ctrl_c_copies_the_selected_text(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot)
        self._clipboard().setText("")
        self._select(w._info_panel, "sensor")
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert self._clipboard().text() == "sensor"

    def test_copy_keeps_line_breaks_and_plain_spaces(self, mini_pixmaps, qtbot):
        from juxt.config import Config, _auto_keys

        axes = {"sensor": ["A B", "C D"], "date": ["d1", "d2"]}
        cfg = Config(template="fake/{sensor}_{date}.png", axes=axes, keys=_auto_keys(axes))
        w = self._window(cfg, mini_pixmaps, qtbot)
        w._info_panel.selectAll()
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        text = self._clipboard().text()
        assert "\n" in text
        assert " " not in text and " " not in text
        assert "A B" in text

    def test_selection_beats_an_axis_key_on_the_same_chord(self, mini_pixmaps, qtbot):
        from juxt.config import Config, _auto_keys

        axes = {"color": ["red", "blue"], "date": ["d1", "d2"]}
        cfg = Config(template="fake/{color}_{date}.png", axes=axes, keys=_auto_keys(axes))
        w = self._window(cfg, mini_pixmaps, qtbot)
        assert w.view.key_to_axis["c"] == 0
        self._clipboard().setText("")
        self._select(w._info_panel, "color")
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert self._clipboard().text() == "color"
        assert w.view._sel is None

    def test_without_a_selection_the_clipboard_is_left_alone(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot)
        self._clipboard().setText("keep me")
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert self._clipboard().text() == "keep me"

    def test_without_a_selection_ctrl_c_still_cancels_command_mode(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot)
        qtbot.keyClick(w.view, Qt.Key.Key_Colon)
        assert w.view._cmd is not None
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert w.view._cmd is None

    def test_off_never_captures_ctrl_c(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, sidebar_copy="off")
        self._clipboard().setText("keep me")
        self._select(w._info_panel, "sensor")
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert self._clipboard().text() == "keep me"

    def test_off_leaves_ctrl_c_to_cancel_command_mode(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, sidebar_copy="off")
        self._select(w._info_panel, "sensor")
        qtbot.keyClick(w.view, Qt.Key.Key_Colon)
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert w.view._cmd is None

    def test_reloaded_settings_switch_the_behaviour(self, viewer_config, mini_pixmaps, qtbot):
        from juxt.settings import Settings

        w = self._window(viewer_config, mini_pixmaps, qtbot)
        w.view.apply_settings(Settings(sidebar_copy="off"))
        self._clipboard().setText("keep me")
        self._select(w._info_panel, "sensor")
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert self._clipboard().text() == "keep me"

        w.view.apply_settings(Settings(sidebar_copy="selected"))
        self._select(w._info_panel, "sensor")
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert self._clipboard().text() == "sensor"

    def test_selection_in_a_hidden_sidebar_is_ignored(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot)
        self._select(w._info_panel, "sensor")
        w._info_dock.hide()
        self._clipboard().setText("keep me")
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert self._clipboard().text() == "keep me"

    def test_shortcut_sidebar_selection_is_copied_too(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, show_keys=True)
        self._select(w._shortcut_panel, "navigate")
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert self._clipboard().text() == "navigate"

    def test_selecting_in_one_sidebar_clears_the_other(self, viewer_config, mini_pixmaps, qtbot):
        w = self._window(viewer_config, mini_pixmaps, qtbot, show_keys=True)
        self._select(w._info_panel, "sensor")
        self._select(w._shortcut_panel, "navigate")
        assert not w._info_panel.textCursor().hasSelection()
        assert w._shortcut_panel.textCursor().hasSelection()
        qtbot.keyClick(w.view, Qt.Key.Key_C, self.CTRL)
        assert self._clipboard().text() == "navigate"


# ---------------------------------------------------------------------------
# Fuzzy matching across the search surfaces
# ---------------------------------------------------------------------------

@pytest.fixture
def fuzzy_view(mini_pixmaps, qtbot):
    """ImageView whose axis values are long enough to match loosely."""
    from juxt.config import Config, _auto_keys
    from juxt.viewer import ImageView

    axes = {"sensor": ["ASCAT", "SMAP", "SMOS"], "date": ["d1", "d2"]}
    cfg = Config(template="fake/{sensor}_{date}.png", axes=axes, keys=_auto_keys(axes))
    pms = {(i, j): list(mini_pixmaps.values())[0] for i in range(3) for j in range(2)}
    v = ImageView(cfg, pms, seek_greedy=True)
    qtbot.addWidget(v)
    return v


class TestSelectionMatching:
    def test_value_picker_matches_a_subsequence(self, fuzzy_view):
        fuzzy_view._sel = {"phase": "value", "query": "smp", "axis_idx": 0, "cursor": 0}
        assert fuzzy_view._sel_candidates() == ["SMAP"]

    def test_value_picker_still_matches_a_prefix(self, fuzzy_view):
        fuzzy_view._sel = {"phase": "value", "query": "sm", "axis_idx": 0, "cursor": 0}
        assert fuzzy_view._sel_candidates() == ["SMAP", "SMOS"]

    def test_greedy_auto_confirm_survives_a_unique_fuzzy_match(self, fuzzy_view):
        fuzzy_view._sel_open_value(0, "smp")
        assert fuzzy_view._sel is None          # confirmed without Enter
        assert fuzzy_view.pos[0] == 1           # SMAP

    def test_axis_search_matches_a_subsequence(self, fuzzy_view):
        fuzzy_view._sel = {"phase": "axis", "query": "snr", "cursor": 0}
        assert fuzzy_view._sel_candidates() == ["sensor"]

    def test_strict_prefix_mode_rejects_the_subsequence(self, fuzzy_view):
        fuzzy_view._seek_fuzzy = False
        fuzzy_view._sel = {"phase": "value", "query": "smp", "axis_idx": 0, "cursor": 0}
        assert fuzzy_view._sel_candidates() == []


class TestCommandMatching:
    def _verb_candidates(self, view, query):
        view._cmd = {"phase": "verb", "query": query, "cursor": 0}
        return view._cmd_candidates()

    def test_initials_reach_a_hyphenated_command(self, image_view):
        assert self._verb_candidates(image_view, "fh")[0] == "fit-height"

    def test_prefix_matches_still_lead(self, image_view):
        assert self._verb_candidates(image_view, "fit")[0] == "fit"

    def test_aliases_are_untouched(self, image_view):
        assert self._verb_candidates(image_view, "q") == ["quit"]

    def test_empty_query_lists_every_command(self, image_view):
        from juxt.viewer import _COMMANDS

        assert self._verb_candidates(image_view, "") == _COMMANDS

    def test_strict_prefix_mode_drops_the_initials_match(self, image_view):
        image_view._seek_fuzzy = False
        assert self._verb_candidates(image_view, "fh") == []

    def test_grid_axis_argument_matches_loosely(self, fuzzy_view):
        assert fuzzy_view._grid_cmd_candidates("snr") == ["sensor"]

    def test_grid_value_argument_matches_loosely(self, fuzzy_view):
        assert fuzzy_view._grid_cmd_candidates("sensor smp") == ["SMAP"]

    def test_grid_value_argument_skips_values_already_named(self, fuzzy_view):
        assert "SMAP" not in fuzzy_view._grid_cmd_candidates("sensor SMAP s")


# ---------------------------------------------------------------------------
# Swapping the Ctrl / Shift modifier roles on axis keys
# ---------------------------------------------------------------------------

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


@pytest.fixture
def swapped_view(viewer_config, mini_pixmaps, qtbot):
    """ImageView with modifiers.swap on: Shift picks, Ctrl reverses."""
    from juxt.viewer import ImageView

    v = ImageView(viewer_config, mini_pixmaps, swap_modifiers=True)
    qtbot.addWidget(v)
    return v


class TestDefaultModifierRoles:
    def test_ctrl_letter_opens_the_picker(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_S, CTRL)
        assert image_view._sel is not None
        assert image_view._sel["axis_idx"] == 0

    def test_shift_letter_steps_backward(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_S, SHIFT)
        assert image_view.pos[0] == 1     # wrapped from 0 backwards
        assert image_view._sel is None

    def test_bare_letter_steps_forward(self, image_view, qtbot):
        qtbot.keyClick(image_view, Qt.Key.Key_S)
        assert image_view.pos[0] == 1


class TestSwappedModifierRoles:
    def test_shift_letter_opens_the_picker(self, swapped_view, qtbot):
        qtbot.keyClick(swapped_view, Qt.Key.Key_S, SHIFT)
        assert swapped_view._sel is not None
        assert swapped_view._sel["axis_idx"] == 0

    def test_ctrl_letter_steps_backward(self, swapped_view, qtbot):
        qtbot.keyClick(swapped_view, Qt.Key.Key_S, CTRL)
        assert swapped_view.pos[0] == 1
        assert swapped_view._sel is None

    def test_bare_letter_still_steps_forward(self, swapped_view, qtbot):
        qtbot.keyClick(swapped_view, Qt.Key.Key_S)
        assert swapped_view.pos[0] == 1

    def test_pin_mode_picker_follows_the_swap(self, swapped_view, qtbot):
        swapped_view.nav_mode = NavMode.PIN
        qtbot.keyClick(swapped_view, Qt.Key.Key_S, SHIFT)
        assert swapped_view._sel is not None

    def test_pin_mode_ignores_the_reverse_modifier(self, swapped_view, qtbot):
        swapped_view.nav_mode = NavMode.PIN
        qtbot.keyClick(swapped_view, Qt.Key.Key_S, CTRL)
        assert swapped_view.pos == [0, 0]     # pin never navigates on a letter
        assert swapped_view._sel is None

    def test_settings_reload_applies_the_swap(self, image_view):
        from juxt.settings import Settings

        image_view.apply_settings(Settings(swap_modifiers=True))
        assert image_view._swap_modifiers is True


class TestModifierRoleConflicts:
    def _conflicts(self, chord, swap):
        from juxt.viewer import _keybinding_conflicts, _parse_key

        key, mods = _parse_key(chord)
        return _keybinding_conflicts({(key, mods): "reload"}, {"s"}, swap)

    def test_ctrl_axis_key_shadows_the_picker_by_default(self):
        assert "tap/pin" in self._conflicts("Ctrl+S", False)[0]

    def test_shift_axis_key_shadows_only_tap_by_default(self):
        assert "tap mode" in self._conflicts("Shift+S", False)[0]

    def test_swapping_moves_the_picker_warning_to_shift(self):
        assert "tap/pin" in self._conflicts("Shift+S", True)[0]

    def test_swapping_moves_the_reverse_warning_to_ctrl(self):
        assert "tap mode" in self._conflicts("Ctrl+S", True)[0]

    def test_a_non_axis_letter_is_still_clean_under_a_modifier(self):
        assert self._conflicts("Ctrl+Z", True) == []


# ---------------------------------------------------------------------------
# Shortcut sidebar (Ctrl+Shift+K)
# ---------------------------------------------------------------------------

@pytest.fixture
def keys_window(viewer_config, mini_pixmaps, qtbot):
    """MainWindow with the shortcut sidebar open and the default chords bound."""
    from juxt.settings import _DEFAULT_KEYBINDINGS
    from juxt.viewer import MainWindow

    w = MainWindow(viewer_config, mini_pixmaps, watch=False, show_keys=True,
                   keybindings=dict(_DEFAULT_KEYBINDINGS))
    qtbot.addWidget(w)
    w.show()
    return w


class TestShortcutPanel:
    def _text(self, window) -> str:
        return window._shortcut_panel.toPlainText()

    def test_starts_closed_by_default(self, viewer_config, mini_pixmaps, qtbot):
        from juxt.viewer import MainWindow

        w = MainWindow(viewer_config, mini_pixmaps, watch=False)
        qtbot.addWidget(w)
        w.show()
        assert not w._shortcut_dock.isVisible()

    def test_show_keys_opens_it_populated(self, keys_window):
        assert keys_window._shortcut_dock.isVisible()
        assert "navigate" in self._text(keys_window)

    def test_toggle_action_closes_and_reopens_it(self, keys_window):
        keys_window._toggle_shortcut_panel()
        assert not keys_window._shortcut_dock.isVisible()
        keys_window._toggle_shortcut_panel()
        assert keys_window._shortcut_dock.isVisible()

    def test_chord_toggles_the_panel(self, keys_window, qtbot):
        qtbot.keyClick(keys_window.view, Qt.Key.Key_K,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        assert not keys_window._shortcut_dock.isVisible()

    def test_keys_command_toggles_the_panel(self, keys_window):
        keys_window.view._cmd_execute("keys")
        assert not keys_window._shortcut_dock.isVisible()

    def test_it_names_the_live_arrow_axes(self, keys_window):
        assert "cycle sensor" in self._text(keys_window)

    def _rows(self, window) -> list[tuple[str, str]]:
        """Every (key, description) pair the panel is showing, flattened.

        Asserted against the section data rather than the rendered text: the
        two now sit in separate table cells, so toPlainText() puts them on
        separate lines and says nothing about which key goes with which
        description.
        """
        sections = window._shortcut_panel._sections(window.view)
        return [row for _title, rows in sections for row in rows]

    def test_it_lists_the_current_axis_keys(self, keys_window):
        assert ("s", "sensor") in self._rows(keys_window)

    def test_it_lists_the_bound_chords(self, keys_window):
        assert ("Ctrl+Shift+K", "toggle-keys") in self._rows(keys_window)

    def test_tap_mode_documents_both_modifiers(self, keys_window):
        rows = self._rows(keys_window)
        assert ("Shift+letter", "step −1 on that axis") in rows
        assert ("Ctrl+letter", "open the value picker for that axis") in rows

    def test_key_and_description_are_separate_cells(self, keys_window):
        html = keys_window._shortcut_panel.toHtml()
        assert "<table" in html.lower()

    def test_headers_and_keys_are_coloured_apart(self, keys_window):
        from juxt import theme

        t = theme.current()
        html = keys_window._shortcut_panel.toHtml().lower()
        assert t.header in html
        assert t.accent in html
        assert t.header != t.accent

    def test_seek_mode_replaces_the_letter_section(self, keys_window):
        keys_window.view._cmd_execute("mode seek")
        text = self._text(keys_window)
        assert "search axes, then values" in text
        assert "step +1 on that axis" not in text

    def test_seek_mode_drops_the_axis_key_list(self, keys_window):
        keys_window.view._cmd_execute("mode seek")
        assert "axis keys" not in self._text(keys_window)

    def test_pin_mode_has_no_reverse_entry(self, keys_window):
        keys_window.view._cmd_execute("mode pin")
        text = self._text(keys_window)
        assert "focus that axis" in text
        assert "step −1 on that axis" not in text

    def test_swapped_modifiers_are_reflected(self, keys_window):
        keys_window.view._swap_modifiers = True
        keys_window._shortcut_panel.refresh(keys_window.view)
        rows = self._rows(keys_window)
        assert ("Shift+letter", "open the value picker for that axis") in rows
        assert ("Ctrl+letter", "step −1 on that axis") in rows

    def test_it_follows_navigation(self, keys_window, qtbot):
        keys_window.view._cmd_execute("mode pin")
        qtbot.keyClick(keys_window.view, Qt.Key.Key_D)   # focus date on ←/→
        assert "cycle date" in self._text(keys_window)

    def test_a_closed_panel_is_not_refreshed(self, keys_window):
        keys_window._toggle_shortcut_panel()             # close it
        before = self._text(keys_window)
        keys_window.view._cmd_execute("mode seek")
        assert self._text(keys_window) == before


class TestShortcutPanelDefaults:
    def test_ctrl_shift_k_is_bound_out_of_the_box(self):
        from juxt.settings import _DEFAULT_KEYBINDINGS

        assert _DEFAULT_KEYBINDINGS["Ctrl+Shift+K"] == "toggle-keys"

    def test_keys_is_a_command(self):
        from juxt.viewer import _COMMANDS

        assert "keys" in _COMMANDS


class TestShortcutPanelLayout:
    """The key column is measured, not fixed, so no chord wraps."""

    def _panel(self, viewer_config, mini_pixmaps, qtbot, width):
        from juxt.settings import _DEFAULT_KEYBINDINGS
        from juxt.viewer import ImageView, ShortcutPanel

        v = ImageView(viewer_config, mini_pixmaps, keybindings=dict(_DEFAULT_KEYBINDINGS))
        qtbot.addWidget(v)
        p = ShortcutPanel()
        qtbot.addWidget(p)
        p.resize(width, 600)
        p.refresh(v)
        return p, v

    def test_column_fits_the_widest_chord(self, viewer_config, mini_pixmaps, qtbot):
        p, v = self._panel(viewer_config, mini_pixmaps, qtbot, 400)
        sections = p._sections(v)
        widest = max(p.fontMetrics().horizontalAdvance(k)
                     for _t, rows in sections for k, _d in rows)
        assert p._key_column_px(sections) >= widest

    def test_column_never_takes_more_than_half_the_panel(self, viewer_config, mini_pixmaps, qtbot):
        p, v = self._panel(viewer_config, mini_pixmaps, qtbot, 200)
        assert p._key_column_px(p._sections(v)) <= max(90, p.viewport().width() // 2)

    def test_resizing_remeasures_instead_of_going_stale(self, viewer_config, mini_pixmaps, qtbot):
        p, _v = self._panel(viewer_config, mini_pixmaps, qtbot, 200)
        narrow = p.toHtml()
        p.resize(600, 600)
        qtbot.wait(10)
        assert p.toHtml() != narrow      # re-rendered against the new width

    def test_refresh_is_not_reentered_by_its_own_resize(self, viewer_config, mini_pixmaps, qtbot):
        p, _v = self._panel(viewer_config, mini_pixmaps, qtbot, 240)
        p.resize(150, 300)
        qtbot.wait(10)
        assert p.toPlainText().count("navigate") == 1   # content not duplicated

    def test_a_long_description_does_not_widen_the_key_column(self, viewer_config, mini_pixmaps, qtbot):
        p, v = self._panel(viewer_config, mini_pixmaps, qtbot, 400)
        before = p._key_column_px(p._sections(v))
        v.axis_names[0] = "an extremely long axis name that wraps for certain"
        after = p._key_column_px(p._sections(v))
        assert after == before


# ---------------------------------------------------------------------------
# skip_missing — cycling over an incomplete datacube
# ---------------------------------------------------------------------------

class TestSkipMissing:
    @pytest.fixture
    def sparse_view(self, viewer_config, qtbot):
        """3 values on axis 0 (config's axis 0 padded); the middle one is missing."""
        from juxt.loader import _error_pixmap
        from juxt.viewer import ImageView

        cfg = viewer_config
        names = list(cfg.axes)
        cfg.axes[names[0]] = ["a", "b", "c"]
        ok = QPixmap(4, 4)
        pixmaps = {}
        n1 = len(cfg.axes[names[1]])
        for i in range(3):
            for j in range(n1):
                pixmaps[(i, j)] = _error_pixmap("x") if i == 1 else ok
        v = ImageView(cfg, pixmaps, skip_missing=True)
        qtbot.addWidget(v)
        v.show()
        return v

    def test_forward_skips_missing(self, sparse_view, qtbot):
        qtbot.keyClick(sparse_view, Qt.Key.Key_Right)
        assert sparse_view.pos[0] == 2

    def test_backward_skips_missing_and_wraps(self, sparse_view, qtbot):
        qtbot.keyClick(sparse_view, Qt.Key.Key_Right)  # 0 → 2
        qtbot.keyClick(sparse_view, Qt.Key.Key_Left)   # 2 → 0
        assert sparse_view.pos[0] == 0

    def test_disabled_shows_placeholder(self, sparse_view, qtbot):
        sparse_view._skip_missing = False
        qtbot.keyClick(sparse_view, Qt.Key.Key_Right)
        assert sparse_view.pos[0] == 1

    def test_all_missing_stays_put(self, sparse_view, qtbot):
        from juxt.loader import _error_pixmap
        for k in list(sparse_view.pixmaps):
            if k[0] != 0:
                sparse_view.pixmaps[k] = _error_pixmap("x")
        qtbot.keyClick(sparse_view, Qt.Key.Key_Right)
        assert sparse_view.pos[0] == 0


class TestMissingCommandsAndDimming:
    @pytest.fixture
    def view(self, viewer_config, qtbot):
        from juxt.loader import _error_pixmap
        from juxt.viewer import ImageView

        cfg = viewer_config
        names = list(cfg.axes)
        cfg.axes[names[0]] = ["a", "b", "c"]
        n1 = len(cfg.axes[names[1]])
        pm = QPixmap(4, 4)
        pixmaps = {(i, j): _error_pixmap("x") if i == 1 else pm
                   for i in range(3) for j in range(n1)}
        v = ImageView(cfg, pixmaps)
        qtbot.addWidget(v)
        return v

    def test_skip_missing_command_toggles_and_sets(self, view):
        view._cmd_execute("skip-missing on")
        assert view._skip_missing is True
        view._cmd_execute("skip-missing off")
        assert view._skip_missing is False
        view._cmd_execute("skip-missing")
        assert view._skip_missing is True

    def test_dim_missing_command(self, view):
        view._cmd_execute("dim-missing on")
        assert view._dim_missing is True

    def test_missing_along(self, view):
        assert view._missing_along(0) == [False, True, False]

    def test_sidebar_marks_missing_values(self, view, qtbot):
        from juxt import theme
        from juxt.viewer import InfoPanel
        dim = theme.current().dim
        panel = InfoPanel()
        qtbot.addWidget(panel)
        view._dim_missing = True
        panel.refresh(view)
        assert dim in panel.toHtml().lower()
        view._dim_missing = False
        panel.refresh(view)
        assert dim not in panel.toHtml().lower()

    def test_gaps_are_marked_on_every_axis_not_just_the_focused_one(self, view, qtbot):
        """Which values are gaps depends on where the other axes stand, so
        every axis is probed at the current position, not only the last moved."""
        from juxt import theme
        from juxt.loader import _error_pixmap
        from juxt.viewer import InfoPanel

        view._dim_missing = True
        view.focus_stack = [0]                      # axis 1 is not in focus
        view.pixmaps[(0, 1)] = _error_pixmap("x")   # a gap on axis 1 at pos 0
        assert view._missing_along(1) == [False, True]

        panel = InfoPanel()
        qtbot.addWidget(panel)
        value = view.axis_values[1][1]
        segment = next(seg for seg in panel._axes_html(view, 400).split("<br>")
                       if value in seg)
        assert f"color:{theme.current().dim}" in segment

    def test_strikethrough_style_draws_a_line_through_a_gap(self, view, qtbot):
        from juxt import theme
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        view._dim_missing = True
        view._missing_style = "dim"
        assert "line-through" not in panel._axes_html(view, 400)
        view._missing_style = "strikethrough"
        html = panel._axes_html(view, 400)
        assert f"color:{theme.current().dim};text-decoration:line-through" in html


# ---------------------------------------------------------------------------
# :subset -- edit the values of one axis
# ---------------------------------------------------------------------------

class TestSubsetCommand:
    @pytest.fixture
    def view(self, flat_config, flat_plot_dir, qtbot):
        """Viewer over real files: sensor A,B x date d1,d2, plus C on disk."""
        from conftest import make_png
        from juxt.loader import preload

        for date in ("d1", "d2"):
            (flat_plot_dir / f"C_{date}.png").write_bytes(make_png())
        pixmaps = preload(flat_config.template, flat_config.axes)
        v = ImageView(flat_config, pixmaps)
        qtbot.addWidget(v)
        v.show()
        return v

    def _type(self, v, qtbot, text):
        for ch in text:
            qtbot.keyClick(v, Qt.Key_Space if ch == " " else getattr(Qt, f"Key_{ch.upper()}"))

    def test_format_and_parse_round_trip(self):
        from juxt.viewer import format_values, parse_values
        vals = ["A", "two words", "d-1"]
        assert format_values(vals) == 'A "two words" d-1'
        assert parse_values(format_values(vals)) == vals

    def test_delete(self, view):
        keep = view.pixmaps[(1, 0)]
        view._cmd_execute("subset sensor B")
        assert view.axis_values[0] == ["B"]
        assert view.pixmaps[(0, 0)] is keep
        assert len(view.pixmaps) == 2

    def test_reorder_carries_images(self, view):
        a, b = view.pixmaps[(0, 0)], view.pixmaps[(1, 0)]
        view._cmd_execute("subset sensor B A")
        assert view.axis_values[0] == ["B", "A"]
        assert view.pixmaps[(0, 0)] is b
        assert view.pixmaps[(1, 0)] is a

    def test_add_loads_new_value_from_disk(self, view):
        from juxt.loader import MissingPixmap
        view._cmd_execute("subset sensor A B C")
        assert view.axis_values[0] == ["A", "B", "C"]
        assert len(view.pixmaps) == 6
        assert not isinstance(view.pixmaps[(2, 1)], MissingPixmap)

    def test_modify_replaces_value(self, view):
        from juxt.loader import MissingPixmap
        view._cmd_execute("subset sensor A C")
        assert view.axis_values[0] == ["A", "C"]
        assert not isinstance(view.pixmaps[(1, 0)], MissingPixmap)

    def test_value_without_files_is_refused(self, view):
        view._cmd_execute("subset sensor A Z")
        assert view.axis_values[0] == ["A", "B"]
        assert "no files" in view._flash_msg

    def test_empty_is_refused(self, view, qtbot):
        view._cmd_execute("subset sensor")
        view._cmd["query"] = ""
        qtbot.keyClick(view, Qt.Key_Return)
        assert view.axis_values[0] == ["A", "B"]
        assert "at least one" in view._flash_msg

    def test_case_snaps_to_existing_value(self, view):
        view._cmd_execute("subset sensor b a")
        assert view.axis_values[0] == ["B", "A"]

    def test_duplicates_are_collapsed(self, view):
        view._cmd_execute("subset sensor A A B")
        assert view.axis_values[0] == ["A", "B"]

    def test_current_position_is_kept(self, view):
        view.pos = [1, 1]                       # sensor B, date d2
        view._cmd_execute("subset sensor B A")  # B moves to index 0
        assert view.pos == [0, 1]

    def test_unknown_axis_flashes_usage(self, view):
        view._cmd_execute("subset nope A")
        assert "usage" in view._flash_msg

    def test_remote_add_without_cache_is_refused(self, view):
        from juxt.config import RemoteConfig
        view.config.remote = RemoteConfig(host="h")
        view._cmd_execute("subset sensor A B C")
        assert view.axis_values[0] == ["A", "B"]
        assert "download cache" in view._flash_msg

    def test_axis_only_opens_editor_prefilled(self, view):
        view._cmd_execute("subset sensor")
        assert view._cmd["axis"] == "sensor"
        assert view._cmd["query"] == "A B"
        assert view._cmd["caret"] == 3

    def test_editor_via_keys(self, view, qtbot):
        qtbot.keyClick(view, Qt.Key_Colon)
        self._type(view, qtbot, "subset")
        qtbot.keyClick(view, Qt.Key_Return)         # -> axis picker
        qtbot.keyClick(view, Qt.Key_Return)         # first axis: sensor
        assert view._cmd["query"] == "A B"
        qtbot.keyClick(view, Qt.Key_Backspace)      # "A "
        qtbot.keyClicks(view, "C")
        qtbot.keyClick(view, Qt.Key_Return)
        assert view.axis_values[0] == ["A", "C"]
        assert view._cmd is None

    def test_tab_completes_from_disk(self, view, qtbot):
        view._cmd_execute("subset sensor")
        qtbot.keyClick(view, Qt.Key_Space)
        qtbot.keyClick(view, Qt.Key_Tab)            # only C is on disk but not in the line
        assert view._cmd["query"] == "A B C "

    def test_escape_leaves_axis_untouched(self, view, qtbot):
        view._cmd_execute("subset sensor")
        qtbot.keyClick(view, Qt.Key_Escape)
        assert view._cmd is None
        assert view.axis_values[0] == ["A", "B"]


class TestSubsetPrompt:
    def test_status_bar_shows_axis_and_values(self, keys_window):
        w = keys_window
        w.resize(1400, 800)         # room for the prompt beside the shortcut dock
        w.view._cmd_execute("subset sensor")
        w._update_status()
        text = w._status_label.text().replace("&nbsp;", " ")
        assert ":subset sensor  A B" in text


# ---------------------------------------------------------------------------
# :values / the sidebar's [+] -- pick the values of an axis from those on disk
# ---------------------------------------------------------------------------

class _LocalSFTP:
    """SFTP stand-in over the real filesystem: lists, stats and 'downloads'."""

    def __init__(self):
        self.fetched: list[str] = []

    def listdir_attr(self, path):
        import os
        from types import SimpleNamespace
        return [SimpleNamespace(filename=n, st_mode=os.lstat(os.path.join(path, n)).st_mode)
                for n in sorted(os.listdir(path))]

    def stat(self, path):
        import os
        st = os.stat(path)
        return type("Attr", (), {"st_mode": st.st_mode, "st_mtime": st.st_mtime})()

    def get(self, remote, local):
        import shutil
        self.fetched.append(remote)
        shutil.copy(remote, local)

    def normalize(self, path):
        import os
        return os.path.realpath(path)


def _tick_all(monkeypatch, ticked=None):
    """Make the value picker tick *ticked* (default: everything, on every
    axis) and apply. `seen["rows"]` records the first column's values."""
    from PySide6.QtWidgets import QDialog
    from juxt.dialogs import ValuesDialog

    seen = {}

    def fake_exec(self):
        import time
        from PySide6.QtWidgets import QApplication
        seen["loading_at_open"] = self.loading
        deadline = time.monotonic() + 5
        while self.loading and time.monotonic() < deadline:   # as a user would wait
            QApplication.processEvents()
            time.sleep(0.005)
        seen["columns"] = list(self.axis_names)
        first = self.panels[0].value_list
        seen["rows"] = [first.item(i).data(Qt.ItemDataRole.UserRole)
                        for i in range(first.count())]
        for panel in self.panels:
            lst = panel.value_list
            for i in range(lst.count()):
                item = lst.item(i)
                val = item.data(Qt.ItemDataRole.UserRole)
                on = ticked is None or val in ticked
                item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ValuesDialog, "exec", fake_exec)
    return seen


class TestValuesPicker:
    @pytest.fixture
    def view(self, flat_config, flat_plot_dir, qtbot):
        """sensor A,B x date d1,d2, plus C on disk."""
        from conftest import make_png
        from juxt.loader import preload

        for date in ("d1", "d2"):
            (flat_plot_dir / f"C_{date}.png").write_bytes(make_png())
        v = ImageView(flat_config, preload(flat_config.template, flat_config.axes))
        qtbot.addWidget(v)
        v.show()
        return v

    def test_lists_disk_values_and_adds_ticked(self, view, qtbot, monkeypatch):
        from juxt.loader import MissingPixmap
        seen = _tick_all(monkeypatch)
        view._cmd_execute("values sensor")
        qtbot.waitUntil(lambda: view.axis_values[0] == ["A", "B", "C"])
        assert seen["rows"] == ["A", "B", "C"]
        assert not isinstance(view.pixmaps[(2, 1)], MissingPixmap)
        assert seen["columns"] == ["sensor"]
        qtbot.waitUntil(lambda: not view._listing_in_progress)

    def test_unticking_removes(self, view, qtbot, monkeypatch):
        _tick_all(monkeypatch, ticked={"B"})
        view._cmd_execute("values sensor")
        qtbot.waitUntil(lambda: view.axis_values[0] == ["B"])

    def test_cancel_leaves_axis(self, view, qtbot, monkeypatch):
        from PySide6.QtWidgets import QDialog
        from juxt.dialogs import ValuesDialog
        opened = []
        monkeypatch.setattr(ValuesDialog, "exec",
                            lambda self: opened.append(1) or QDialog.DialogCode.Rejected)
        view._cmd_execute("values sensor")
        qtbot.waitUntil(lambda: bool(opened))
        assert view.axis_values[0] == ["A", "B"]

    def test_axis_name_ignores_case(self, view, qtbot, monkeypatch):
        _tick_all(monkeypatch)
        view._cmd_execute("values SENSOR")
        qtbot.waitUntil(lambda: len(view.axis_values[0]) == 3)

    def test_unknown_axis_flashes_usage(self, view):
        view._cmd_execute("values nope")
        assert "usage" in view._flash_msg

    def test_busy_is_refused(self, view):
        view._reload_in_progress = True
        view.open_values_dialog(0)
        assert "busy" in view._flash_msg

    def test_reload_waits_for_the_listing(self, view):
        view._listing_in_progress = True
        view._do_reload()
        assert not view._reload_in_progress
        view._listing_in_progress = False

    def test_dialog_opens_before_the_listing(self, view, monkeypatch):
        seen = _tick_all(monkeypatch)
        view.open_values_dialog(0)
        assert seen["loading_at_open"] is True
        assert seen["rows"] == ["A", "B", "C"]

    def test_listing_arriving_after_close_is_ignored(self, view):
        view._listing_in_progress = True
        view._on_values_found(("sensor", ["A", "B", "C"]))
        assert view.axis_values[0] == ["A", "B"]
        view._on_values_found((None, None))   # end of the search
        assert not view._listing_in_progress

    def test_listing_error_shows_in_the_open_dialog(self, view, qtbot):
        from juxt.dialogs import ValuesDialog
        dlg = ValuesDialog({"sensor": ["A", "B"]})
        qtbot.addWidget(dlg)
        view._values_dlg = dlg
        view._on_values_found(("sensor", ValueError("boom")))
        assert not dlg.loading
        assert "boom" in dlg.panels[0].hint.text()
        view._values_dlg = None

    def test_axes_changing_while_open_drops_the_edit(self, view, monkeypatch):
        from PySide6.QtWidgets import QDialog
        from juxt.dialogs import ValuesDialog

        def exec_and_change_axes(self):
            view._axes_gen += 1
            return QDialog.DialogCode.Accepted
        monkeypatch.setattr(ValuesDialog, "exec", exec_and_change_axes)
        monkeypatch.setattr(ValuesDialog, "values", lambda self: {"sensor": ["A"]})
        view.open_values_dialog(0)
        assert view.axis_values[0] == ["A", "B"]
        assert "changed meanwhile" in view._flash_msg

    def test_adding_shows_the_loading_dialog(self, view, monkeypatch):
        from PySide6.QtWidgets import QProgressDialog
        shown = []
        orig = ImageView._load_dialog

        def spy(self, label, total):
            dlg = orig(self, label, total)
            shown.append((label, total))
            return dlg
        monkeypatch.setattr(ImageView, "_load_dialog", spy)
        view._do_subset(0, ["A", "B", "C"])
        assert shown == [("Loading 2 images…", 2)]
        assert view.axis_values[0] == ["A", "B", "C"]

    def test_cancelling_the_load_leaves_axis(self, view, monkeypatch):
        from PySide6.QtWidgets import QProgressDialog
        monkeypatch.setattr(QProgressDialog, "wasCanceled", lambda self: True)
        view._do_subset(0, ["A", "B", "C"])
        assert view.axis_values[0] == ["A", "B"]
        assert "cancelled" in view._flash_msg

    def test_subset_interactive_offers_every_axis(self, view, qtbot, monkeypatch):
        seen = _tick_all(monkeypatch)
        view._cmd_execute("subset-interactive")
        qtbot.waitUntil(lambda: view.axis_values[0] == ["A", "B", "C"])
        assert seen["columns"] == ["sensor", "date"]

    def test_joint_edit_changes_several_axes_at_once(self, view, qtbot, monkeypatch):
        _tick_all(monkeypatch, ticked={"B", "C", "d2"})
        view._cmd_execute("subset-interactive")
        qtbot.waitUntil(lambda: view.axis_values == [["B", "C"], ["d2"]])
        assert "sensor +1 −1" in view._flash_msg and "date +0 −1" in view._flash_msg

    def test_picked_values_keep_their_case(self, view, flat_plot_dir):
        """Unlike typed :subset values, picked ones are exact file names."""
        from conftest import make_png
        for date in ("d1", "d2"):
            (flat_plot_dir / f"b_{date}.png").write_bytes(make_png())
        view._do_subset(0, ["A", "B", "b"], snap_case=False)
        assert view.axis_values[0] == ["A", "B", "b"]


class TestRemoteValues:
    @pytest.fixture
    def view(self, flat_config, flat_plot_dir, tmp_path, qtbot, monkeypatch):
        """A 'remote' session whose host is the local filesystem."""
        from conftest import make_png
        from juxt.config import Config, RemoteConfig
        from juxt.loader import preload

        for date in ("d1", "d2"):
            (flat_plot_dir / f"C_{date}.png").write_bytes(make_png())
        cfg = Config(template=flat_config.template, axes=flat_config.axes,
                     keys=flat_config.keys, remote=RemoteConfig(host="h"))
        cache = tmp_path / "cache"
        cache.mkdir()
        sftp = _LocalSFTP()
        monkeypatch.setattr("juxt.viewer._shared_sftp", lambda conn, remote, pw: sftp)
        mtimes = {(0, 0): 1.0, (1, 1): 2.0}
        v = ImageView(cfg, preload(cfg.template, cfg.axes), remote_tmpdir=str(cache),
                      remote_mtimes=mtimes, watch=False)
        v._sftp = sftp
        qtbot.addWidget(v)
        v.show()
        return v

    def test_subset_add_downloads_new_images(self, view, qtbot):
        from juxt.loader import MissingPixmap
        view._do_subset(0, ["A", "B", "C"])
        qtbot.waitUntil(lambda: view.axis_values[0] == ["A", "B", "C"])
        assert len(view._sftp.fetched) == 2
        assert not isinstance(view.pixmaps[(2, 0)], MissingPixmap)
        assert set(view._remote_mtimes) == {(0, 0), (1, 1), (2, 0), (2, 1)}
        assert not view._reload_in_progress

    def test_download_then_load_in_one_dialog(self, view, qtbot, monkeypatch):
        labels = []
        orig = ImageView._load_dialog

        def spy(self, label, total):
            dlg = orig(self, label, total)
            labels.append((label, total))
            dlg.setLabelText = lambda text, _o=dlg.setLabelText: (labels.append(text), _o(text))
            return dlg
        monkeypatch.setattr(ImageView, "_load_dialog", spy)
        view._do_subset(0, ["A", "B", "C"])
        qtbot.waitUntil(lambda: view.axis_values[0] == ["A", "B", "C"])
        assert labels == [("Downloading 2 images…", 4), "Loading 2 images…"]

    def test_reorder_and_add_remaps_mtimes(self, view, qtbot):
        view._do_subset(0, ["C", "B"])
        qtbot.waitUntil(lambda: view.axis_values[0] == ["C", "B"])
        # B moved from index 1 to 1, A dropped, C new at 0
        assert view._remote_mtimes[(1, 1)] == 2.0
        assert (0, 0) in view._remote_mtimes and view._remote_mtimes[(0, 0)] != 1.0

    def test_value_without_files_is_refused(self, view, qtbot):
        view._do_subset(0, ["A", "B", "Z"])
        qtbot.waitUntil(lambda: not view._reload_in_progress)
        assert view.axis_values[0] == ["A", "B"]
        assert "no files" in view._flash_msg

    def test_picker_lists_over_sftp(self, view, qtbot, monkeypatch):
        seen = _tick_all(monkeypatch)
        view.open_values_dialog(0)
        qtbot.waitUntil(lambda: view.axis_values[0] == ["A", "B", "C"])
        assert seen["rows"] == ["A", "B", "C"]

    def test_stale_download_is_dropped(self, view):
        view._on_subset_downloaded({"gen": view._axes_gen - 1})
        assert view.axis_values[0] == ["A", "B"]
        assert "changed meanwhile" in view._flash_msg

    def test_cancelled_download_leaves_axis(self, view):
        view._reload_in_progress = True
        view._on_subset_downloaded(None)
        assert view.axis_values[0] == ["A", "B"]
        assert not view._reload_in_progress

    def test_poll_from_before_an_axis_change_is_ignored(self, view):
        before = view.pixmaps[(0, 0)]
        view._apply_remote_poll((view._axes_gen - 1, [((0, 0), None)]))
        assert view.pixmaps[(0, 0)] is before

    def test_lost_connection_keeps_the_images_and_recovers(self, view, qtbot, monkeypatch):
        """A poll over a broken connection leaves the loaded images alone,
        says so once, and the next poll that gets through clears it."""
        from juxt.loader import RemoteConnectionLost

        before = dict(view.pixmaps)
        down = {"v": True}

        def poll(*a, **kw):
            if down["v"]:
                raise RemoteConnectionLost("connection lost: Socket is closed")
            return []

        monkeypatch.setattr("juxt.loader.poll_remote_with_sftp", poll)
        view._start_poll_worker()
        qtbot.waitUntil(lambda: not view._poll_in_progress)
        assert view._remote_offline
        assert "unreachable" in view._flash_msg
        assert view.pixmaps == before

        view._flash_msg = None
        view._start_poll_worker()
        qtbot.waitUntil(lambda: not view._poll_in_progress)
        assert view._flash_msg is None          # not repeated on every poll

        down["v"] = False
        view._start_poll_worker()
        qtbot.waitUntil(lambda: not view._poll_in_progress)
        assert not view._remote_offline
        assert "reachable again" in view._flash_msg
        assert view.pixmaps == before


class TestSidebarValuesButton:
    def _panel(self, image_view, qtbot):
        from juxt.viewer import InfoPanel
        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.resize(300, 600)
        panel.show()
        panel.refresh(image_view)
        return panel

    def test_every_axis_has_a_button(self, image_view, qtbot):
        html = self._panel(image_view, qtbot).toHtml()
        for i in range(len(image_view.axis_names)):
            assert f'href="juxt:edit/{i}"' in html

    def test_click_emits_axis(self, image_view, qtbot):
        panel = self._panel(image_view, qtbot)
        clicks = []
        panel.edit_clicked.connect(clicks.append)
        start, _end = panel._fragment_span_for_href("juxt:edit/1")
        cursor = QTextCursor(panel.document())
        cursor.setPosition(start + 1)
        pos = panel.cursorRect(cursor).center()
        qtbot.mouseClick(panel.viewport(), Qt.MouseButton.LeftButton, pos=pos)
        assert clicks == [1]

    def test_window_wires_button_to_picker(self, main_window, monkeypatch):
        opened = []
        monkeypatch.setattr(main_window.view, "open_values_dialog", opened.append)
        main_window._info_panel.edit_clicked.disconnect()
        main_window._info_panel.edit_clicked.connect(main_window.view.open_values_dialog)
        main_window._info_panel.edit_clicked.emit(0)
        assert opened == [0]

    def test_status_bar_names_the_busy_task(self, main_window):
        v = main_window.view
        v._reload_in_progress = True
        v._busy_label = "listing sensor values…"
        main_window._update_status()
        assert "listing sensor values…" in main_window._status_label._full_plain
        v._reload_in_progress = False

    def test_status_bar_quiet_while_the_picker_searches(self, main_window):
        v = main_window.view
        v._listing_in_progress = True
        main_window._update_status()
        assert "…" not in main_window._status_label._full_plain
        v._listing_in_progress = False


class TestSetValuesAcrossAxes:
    """_set_values edits several axes in one pass, loading only new combinations."""

    @pytest.fixture
    def view(self, flat_config, flat_plot_dir, qtbot):
        from conftest import make_png
        from juxt.loader import preload
        for sensor, date in [("C", "d1"), ("C", "d3"), ("A", "d3")]:
            (flat_plot_dir / f"{sensor}_{date}.png").write_bytes(make_png())
        v = ImageView(flat_config, preload(flat_config.template, flat_config.axes))
        qtbot.addWidget(v)
        v.show()
        return v

    def test_adds_on_two_axes_loads_the_cross_combinations(self, view, monkeypatch):
        from juxt.loader import MissingPixmap
        from PySide6.QtGui import QImage

        loaded = []     # images are read as QImages, in the loader's threads
        monkeypatch.setattr("juxt.loader.QImage",
                            lambda *a: loaded.append(a) or QImage(*a))
        keep = view.pixmaps[(0, 0)]
        view._set_values({0: ["A", "B", "C"], 1: ["d1", "d2", "d3"]})
        assert view.axis_values == [["A", "B", "C"], ["d1", "d2", "d3"]]
        assert view.pixmaps[(0, 0)] is keep
        assert len(view.pixmaps) == 9
        assert len([a for a in loaded if a]) == 5     # 9 combinations, 4 kept
        assert not isinstance(view.pixmaps[(2, 2)], MissingPixmap)   # C_d3
        assert isinstance(view.pixmaps[(1, 2)], MissingPixmap)       # no B_d3

    def test_remove_on_one_add_on_another(self, view):
        view._set_values({0: ["A"], 1: ["d1", "d3"]})
        assert view.axis_values == [["A"], ["d1", "d3"]]
        assert len(view.pixmaps) == 2

    def test_value_only_found_with_dropped_values_is_refused(self, view):
        """d3 exists for A and C, but neither stays."""
        view._set_values({0: ["B"], 1: ["d1", "d3"]})
        assert view.axis_values == [["A", "B"], ["d1", "d2"]]
        assert "no files for date=d3" in view._flash_msg

    def test_added_value_without_any_file_is_refused(self, view):
        view._set_values({0: ["A", "B", "Z"], 1: ["d1", "d3"]})
        assert view.axis_values == [["A", "B"], ["d1", "d2"]]
        assert "no files for sensor=Z" in view._flash_msg

    def test_empty_axis_is_refused(self, view):
        view._set_values({0: ["A"], 1: []})
        assert view.axis_values == [["A", "B"], ["d1", "d2"]]


# ---------------------------------------------------------------------------
# :copy-cli-command
# ---------------------------------------------------------------------------

class TestCopyCliCommand:
    @staticmethod
    def _reparse(monkeypatch, cmd):
        import shlex

        from juxt.__main__ import _parse_args

        argv = shlex.split(cmd)
        assert argv[0] == "juxt"
        monkeypatch.setattr("sys.argv", argv)
        return _parse_args()

    def test_pins_every_axis_to_its_current_values(self, image_view, monkeypatch):
        args, pins = self._reparse(monkeypatch, image_view.cli_command())
        assert args.path == image_view.config.template
        assert pins == dict(zip(image_view.axis_names, image_view.axis_values))

    def test_follows_a_subset(self, image_view, monkeypatch):
        image_view.axis_values[0] = image_view.axis_values[0][::-1]
        _args, pins = self._reparse(monkeypatch, image_view.cli_command())
        assert pins[image_view.axis_names[0]] == image_view.axis_values[0]

    def test_awkward_values_survive_the_shell(self, image_view, monkeypatch):
        monkeypatch.setattr("juxt.viewer.sys.platform", "linux")   # POSIX quoting
        image_view.axis_values[0] = ["a b", "it's", "x*y"]
        _args, pins = self._reparse(monkeypatch, image_view.cli_command())
        a_b, its, pattern = pins[image_view.axis_names[0]]
        assert (a_b, its) == ("a b", "it's")
        # A value that reads as a pattern is escaped to match only itself.
        assert pattern.matches("x*y") and not pattern.matches("xzy")

    def test_values_that_look_like_patterns_stay_literal(self, image_view, monkeypatch):
        from juxt.detect import order_pinned
        monkeypatch.setattr("juxt.viewer.sys.platform", "linux")
        values = ["run[1]", "a?", "re:b", "plain"]
        image_view.axis_values[0] = values
        _args, pins = self._reparse(monkeypatch, image_view.cli_command())
        lookalikes = values + ["run1", "ab", "b"]
        assert order_pinned(pins[image_view.axis_names[0]], lookalikes) == values

    def test_reserved_axis_names_are_pinned_with_pin(self, image_view, monkeypatch):
        image_view.axis_names[0] = "grid"
        cmd = image_view.cli_command()
        assert " --pin grid " in cmd
        args, pins = self._reparse(monkeypatch, cmd)
        assert args.grid is None
        assert pins == dict(zip(image_view.axis_names, image_view.axis_values))

    def test_carries_locked_axes_and_grid(self, image_view, monkeypatch):
        name = image_view.axis_names[0]
        image_view._cmd_execute(f"axis-h {image_view.axis_names[1]}")
        image_view._enter_grid(0, [0], (1, 1))
        image_view._grid_sharex = False
        args, _pins = self._reparse(monkeypatch, image_view.cli_command())
        assert args.axis_h == image_view.axis_names[1]
        assert args.grid == name
        assert args.grid_values == [image_view.axis_values[0][0]]
        assert args.grid_layout == "1x1"
        assert args.no_sharex is True and args.no_sharey is False

    @pytest.mark.parametrize("arg, quoted", [
        (r"C:\data\run_1\x.png", r"C:\data\run_1\x.png"),
        ("it's", '"it\'s"'),
        ("a,b", '"a,b"'),
        ("a b", '"a b"'),
        ("plots/{sensor}.png", '"plots/{sensor}.png"'),
        ('say "hi"', '"say \\"hi\\""'),
    ])
    def test_windows_quoting(self, monkeypatch, arg, quoted):
        from juxt.viewer import _shell_quote

        monkeypatch.setattr("juxt.viewer.sys.platform", "win32")
        assert _shell_quote(arg) == quoted

    def test_remote_template_gets_a_host_prefix(self, image_view):
        from juxt.config import RemoteConfig

        image_view.config.remote = RemoteConfig(host="box", user="me")
        import shlex

        assert shlex.split(image_view.cli_command())[1] == f"me@box:{image_view.config.template}"

    def test_command_copies_to_the_clipboard(self, image_view):
        from PySide6.QtWidgets import QApplication

        image_view._cmd_execute("copy-cli-command")
        assert QApplication.clipboard().text() == image_view.cli_command()

    def test_sidebar_button_copies_it(self, viewer_config, mini_pixmaps, qtbot):
        from PySide6.QtWidgets import QApplication

        from juxt.viewer import MainWindow

        w = MainWindow(viewer_config, mini_pixmaps, watch=False)
        qtbot.addWidget(w)
        w._info_cli_button.click()
        assert QApplication.clipboard().text() == w.view.cli_command()


# ---------------------------------------------------------------------------
# :pattern and the current subset (pattern.subset, --keep-subset / --ignore-subset)
# ---------------------------------------------------------------------------

class _PatternTree:
    """`root/r1/{a}/{b}.png` with a subset a=[x, y], b=[p] on show; the new
    pattern turns `r1` into `{ref}`.  r2 holds a value (`w`) r1 lacks."""

    TREE = {"r1": (["x", "y", "z"], ["p", "q"]), "r2": (["x", "y", "w"], ["p", "q"])}

    @pytest.fixture
    def view(self, tmp_path, qtbot):
        from PySide6.QtGui import QPixmap

        from conftest import make_png
        from juxt.config import Config, _auto_keys
        from juxt.viewer import ImageView

        for ref, (avals, bvals) in self.TREE.items():
            for a in avals:
                for b in bvals:
                    f = tmp_path / ref / a / f"{b}.png"
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(make_png())
        self.root = tmp_path.as_posix()
        axes = {"a": ["x", "y"], "b": ["p"]}
        template = f"{self.root}/r1/{{a}}/{{b}}.png"
        pixmaps = {(i, 0): QPixmap(template.format(a=a, b="p")) for i, a in enumerate(axes["a"])}
        v = ImageView(Config(template=template, axes=axes, keys=_auto_keys(axes)),
                      pixmaps, watch=False)
        qtbot.addWidget(v)
        return v

    @property
    def new_pattern(self):
        return f"{self.root}/{{ref}}/{{a}}/{{b}}.png"

    @staticmethod
    def _axes(v):
        return {n: sorted(vs) for n, vs in zip(v.axis_names, v.axis_values)}

    def _run(self, v, qtbot, subset):
        with qtbot.waitSignal(v.config_changed, timeout=5000):
            v._do_pattern(self.new_pattern, subset)



class TestPatternSubset(_PatternTree):
    def test_keep_pins_the_shared_axes(self, view, qtbot):
        self._run(view, qtbot, "keep")
        assert self._axes(view) == {"ref": ["r1", "r2"], "a": ["x", "y"], "b": ["p"]}
        assert len(view.pixmaps) == 4

    def test_images_on_show_are_not_read_again(self, view, qtbot, monkeypatch):
        old = {view._key_to_path(k): pm.cacheKey() for k, pm in view.pixmaps.items()}
        from PySide6.QtGui import QImage

        read = []       # images are read as QImages, in the loader's threads
        monkeypatch.setattr("juxt.loader.QImage", lambda path: read.append(path) or QImage(path))
        self._run(view, qtbot, "keep")
        reused = {view._key_to_path(k): pm.cacheKey() for k, pm in view.pixmaps.items()
                  if view._key_to_path(k) in old}
        assert reused == old
        assert sorted(read) == sorted(p.replace("/r1/", "/r2/") for p in old)

    def test_ignore_scans_everything_afresh(self, view, qtbot):
        self._run(view, qtbot, "ignore")
        assert self._axes(view) == {"ref": ["r1", "r2"], "a": ["w", "x", "y", "z"],
                                    "b": ["p", "q"]}

    def test_flags_override_the_setting(self, view, qtbot, monkeypatch):
        monkeypatch.setattr("juxt.dialogs.PatternSubsetDialog.exec",
                            lambda self: pytest.fail("asked despite a flag"))
        view._pattern_subset = "gui"
        with qtbot.waitSignal(view.config_changed, timeout=5000):
            view._cmd_execute(f"pattern {self.new_pattern} --keep-subset")
        assert self._axes(view)["a"] == ["x", "y"]

    def test_gui_asks_and_follows_the_answer(self, view, qtbot, monkeypatch):
        seen = {}

        def _exec(dlg):
            seen["buttons"] = sorted(dlg.choice_buttons)
            dlg.choice = "ignore"
            return 1

        monkeypatch.setattr("juxt.dialogs.PatternSubsetDialog.exec", _exec)
        self._run(view, qtbot, "gui")
        assert seen["buttons"] == ["ignore", "keep"]
        assert self._axes(view)["b"] == ["p", "q"]

    def test_gui_cancel_leaves_the_view_alone(self, view, qtbot, monkeypatch):
        monkeypatch.setattr("juxt.dialogs.PatternSubsetDialog.exec", lambda dlg: 0)
        view._do_pattern(self.new_pattern, "gui")
        qtbot.waitUntil(lambda: not view._reload_in_progress, timeout=5000)
        assert view.axis_names == ["a", "b"]
        assert view._flash_msg == "pattern unchanged"

    def _ask_cli(self, view, qtbot):
        view._do_pattern(self.new_pattern, "cli")
        qtbot.waitUntil(lambda: view._pattern_choice is not None, timeout=5000)

    def test_cli_shows_both_counts(self, view, qtbot):
        self._ask_cli(view, qtbot)
        prompt, details = view.pattern_choice_text()
        assert "keep subset: 4 images (×2)" in prompt
        assert "ignore subset: 16 images (×8)" in prompt
        assert "ref new (2)" in details and "a 2→4" in details

    @pytest.mark.parametrize("key, a_values", [("K", ["x", "y"]), ("I", ["w", "x", "y", "z"])])
    def test_cli_key_picks(self, view, qtbot, key, a_values):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self._ask_cli(view, qtbot)
        with qtbot.waitSignal(view.config_changed, timeout=5000):
            QTest.keyClick(view, getattr(Qt, f"Key_{key}"))
        assert self._axes(view)["a"] == a_values

    def test_cli_escape_cancels(self, view, qtbot):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        self._ask_cli(view, qtbot)
        QTest.keyClick(view, Qt.Key_Escape)
        assert view._pattern_choice is None and not view._reload_in_progress
        assert view.axis_names == ["a", "b"]

    def test_no_question_when_both_choices_agree(self, view, qtbot, monkeypatch):
        monkeypatch.setattr("juxt.dialogs.PatternSubsetDialog.exec",
                            lambda self: pytest.fail("asked with nothing to choose"))
        view.axis_values[0] = ["w", "x", "y", "z"]        # already everything
        view.axis_values[1] = ["p", "q"]
        view.config.axes = dict(zip(view.axis_names, view.axis_values))
        self._run(view, qtbot, "gui")
        assert self._axes(view)["ref"] == ["r1", "r2"]

    def test_keep_finding_nothing_fails_with_a_hint(self, view, qtbot):
        view.axis_values[0] = ["nope"]
        view._do_pattern(self.new_pattern, "keep")
        qtbot.waitUntil(lambda: not view._reload_in_progress, timeout=5000)
        assert view.axis_names == ["a", "b"]
        assert "--ignore-subset" in view._flash_msg


class TestPatternSmart(_PatternTree):
    """`pattern.subset: smart`: keep the subset, and open the value picker
    only for values the old pattern did not have on disk (`w`, under r2)."""

    def _picker(self, monkeypatch, tick):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QDialog

        seen = {}

        def _exec(dlg):
            seen.update({p.axis_name: {it.data(Qt.ItemDataRole.UserRole):
                                       it.checkState() == Qt.CheckState.Checked
                                       for it in p._items()} for p in dlg.panels})
            return QDialog.DialogCode.Accepted

        monkeypatch.setattr("juxt.dialogs.ValuesDialog.exec", _exec)
        monkeypatch.setattr("juxt.dialogs.ValuesDialog.values", lambda dlg: tick)
        return seen

    def test_symmetric_tree_loads_without_asking(self, view, qtbot, monkeypatch):
        import shutil

        shutil.rmtree(f"{self.root}/r2/w")
        monkeypatch.setattr("juxt.dialogs.ValuesDialog.exec",
                            lambda dlg: pytest.fail("asked with no new values"))
        self._run(view, qtbot, "smart")
        assert self._axes(view) == {"ref": ["r1", "r2"], "a": ["x", "y"], "b": ["p"]}

    def test_values_left_out_before_are_not_new(self, view, qtbot, monkeypatch):
        """z and q exist under the old pattern too: deselected, not new."""
        seen = self._picker(monkeypatch, {"a": ["x", "y", "w"], "ref": ["r1", "r2"]})
        self._run(view, qtbot, "smart")
        assert seen == {"a": {"x": True, "y": True, "w": False},
                        "ref": {"r1": True, "r2": True}}

    def test_picked_values_are_loaded(self, view, qtbot, monkeypatch):
        self._picker(monkeypatch, {"a": ["x", "y", "w"], "ref": ["r2"]})
        self._run(view, qtbot, "smart")
        assert self._axes(view) == {"ref": ["r2"], "a": ["w", "x", "y"], "b": ["p"]}

    def test_cancel_leaves_the_view_alone(self, view, qtbot, monkeypatch):
        monkeypatch.setattr("juxt.dialogs.ValuesDialog.exec", lambda dlg: 0)
        view._do_pattern(self.new_pattern, "smart")
        qtbot.waitUntil(lambda: not view._reload_in_progress, timeout=5000)
        assert view.axis_names == ["a", "b"]
        assert view._flash_msg == "pattern unchanged"


class TestPatternHelpers:
    @pytest.mark.parametrize("arg, expected", [
        ("p/{a}.png", ("p/{a}.png", None)),
        ("p/{a}.png --keep-subset", ("p/{a}.png", "keep")),
        ("--ignore-subset p/{a}.png", ("p/{a}.png", "ignore")),
        ("p/{a}.png --keep-subset --ignore-subset", ("p/{a}.png", "ignore")),
    ])
    def test_split_pattern_flags(self, arg, expected):
        from juxt.viewer import _split_pattern_flags

        assert _split_pattern_flags(arg) == expected

    def test_axis_count_changes(self):
        from juxt.viewer import _axis_count_changes

        assert _axis_count_changes({"a": 2, "b": 1, "c": 3}, {"ref": 2, "a": 4, "b": 1}) == [
            "ref new (2)", "a 2→4", "c gone"]

    def test_dialog_marks_changes_and_answers(self, qtbot):
        from juxt.dialogs import PatternSubsetDialog

        dlg = PatternSubsetDialog({"a": 2, "b": 1},
                                  {"keep": {"ref": 2, "a": 2, "b": 1},
                                   "ignore": {"ref": 2, "a": 4, "b": 2}})
        qtbot.addWidget(dlg)
        assert dlg.choice_buttons["keep"].isDefault()
        dlg.choice_buttons["ignore"].click()
        assert dlg.choice == "ignore"


# ---------------------------------------------------------------------------
# Command line editing: word keys, axis completion, click to place the caret
# ---------------------------------------------------------------------------

def _key(view, key, mods=Qt.KeyboardModifier.NoModifier):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent

    return view._cmd_handle_key(QKeyEvent(QEvent.Type.KeyPress, key, mods))


def _open_arg(view, verb, query, caret=None):
    view._cmd = {"phase": "arg", "verb": verb, "query": query, "cursor": 0,
                 "caret": len(query) if caret is None else caret}


class TestWordEditing:
    CTRL = Qt.KeyboardModifier.ControlModifier

    @pytest.mark.parametrize("text, pos, left, right", [
        ("a/sm_vs_peat/{plot}.png", 23, 20, 23),
        ("a/sm_vs_peat/{plot}.png", 13, 2, 18),
        ("a/sm_vs_peat/{plot}.png", 0, 0, 1),
    ])
    def test_word_boundaries(self, text, pos, left, right):
        from juxt.viewer import _word_left, _word_right

        assert (_word_left(text, pos), _word_right(text, pos)) == (left, right)

    def test_ctrl_backspace_deletes_the_word_before_the_caret(self, image_view):
        _open_arg(image_view, "pattern", "a/sm_vs_peat/{plot}.png", caret=12)
        _key(image_view, Qt.Key.Key_Backspace, self.CTRL)
        assert image_view._cmd["query"] == "a//{plot}.png"
        assert image_view._cmd["caret"] == 2

    def test_ctrl_delete_deletes_the_word_after_the_caret(self, image_view):
        _open_arg(image_view, "pattern", "a/sm_vs_peat/{plot}.png", caret=1)
        _key(image_view, Qt.Key.Key_Delete, self.CTRL)
        assert image_view._cmd["query"] == "a/{plot}.png"

    def test_ctrl_arrows_jump_words(self, image_view):
        _open_arg(image_view, "pattern", "a/sm_vs_peat/{plot}.png", caret=0)
        _key(image_view, Qt.Key.Key_Right, self.CTRL)
        _key(image_view, Qt.Key.Key_Right, self.CTRL)
        assert image_view._cmd["caret"] == 12
        _key(image_view, Qt.Key.Key_Left, self.CTRL)
        assert image_view._cmd["caret"] == 2

    def test_ctrl_backspace_in_the_command_name(self, image_view):
        image_view._cmd = {"phase": "verb", "query": "grid-lay", "cursor": 0}
        _key(image_view, Qt.Key.Key_Backspace, self.CTRL)
        assert image_view._cmd["query"] == "grid-"


class TestAxisArgCompletion:
    """Tab in :remove-value / :remove-axis / :change-key (axes sensor, date)."""

    def _tab(self, view, verb, query):
        _open_arg(view, verb, query)
        _key(view, Qt.Key.Key_Tab)
        return view._cmd["query"], view._tab_matches

    def test_empty_lists_the_axes(self, image_view):
        assert self._tab(image_view, "remove-value", "") == ("", ["sensor", "date"])

    def test_completes_the_axis_and_moves_on(self, image_view):
        assert self._tab(image_view, "remove-value", "se") == ("sensor ", [])

    def test_lists_and_completes_values(self, image_view):
        import os

        vals = image_view.axis_values[1]
        query, matches = self._tab(image_view, "remove-value", "date ")
        assert (query, matches) == ("date " + os.path.commonprefix(vals), vals)
        assert self._tab(image_view, "remove-value", f"date {vals[1]}")[0] == f"date {vals[1]}"

    def test_remove_axis_takes_no_trailing_space(self, image_view):
        assert self._tab(image_view, "remove-axis", "da")[0] == "date"

    def test_no_match_says_so(self, image_view):
        assert self._tab(image_view, "remove-value", "zz")[1] == ["(no match)"]


class TestStatusBarExtras:
    def test_image_count(self, main_window):
        from juxt.loader import MissingPixmap

        assert main_window._image_count_text() == "4 images"
        main_window.view.pixmaps[(0, 0)] = MissingPixmap(4, 4)
        assert main_window._image_count_text() == "3/4 images"

    def test_count_shows_when_idle(self, main_window, qtbot):
        main_window.show()
        qtbot.waitExposed(main_window)
        main_window.view._flash_msg = None
        main_window._update_status()
        assert main_window._help_label.text() == "4 images"

    def _pattern(self, main_window, query, caret=None):
        from PySide6.QtWidgets import QApplication

        main_window.show()
        QApplication.processEvents()
        _open_arg(main_window.view, "pattern", query, caret)
        main_window._update_status()

    def test_long_pattern_uses_the_width(self, main_window):
        """A query too long for the bar fills the room left of the hint,
        however wide the screen lets the window be (not a fixed 55)."""
        from PySide6.QtWidgets import QApplication

        self._pattern(main_window, "/data/" + "x" * 400 + "/{sensor}_{date}.png")
        QApplication.processEvents()
        main_window._update_status()
        lab = main_window._status_label
        fm = lab.fontMetrics()
        used = fm.horizontalAdvance(lab._full_plain)
        assert used >= lab.contentsRect().width() - 4 * fm.horizontalAdvance("x") - 16

    @pytest.mark.parametrize("width", [700, 1400, 2560])
    def test_prompt_fits_next_to_the_hint(self, main_window, width):
        """The query is cut to what the label really has room for, so it is
        never elided on top (which would hide its end and the caret)."""
        from PySide6.QtWidgets import QApplication

        main_window.resize(width, 400)
        self._pattern(main_window, "/data/" + "x" * 300 + "/{sensor}_{date}.png")
        QApplication.processEvents()
        main_window._update_status()
        lab = main_window._status_label
        assert lab.fontMetrics().horizontalAdvance(lab._full_plain) <= lab.contentsRect().width()

    def test_click_places_the_caret(self, main_window):
        query = "plots/{sensor}_{date}.png"
        self._pattern(main_window, query)
        head = main_window._prompt_map[0]
        fm = main_window._status_label.fontMetrics()
        target = query.index("{date}")
        main_window._on_status_clicked(fm.horizontalAdvance(head + query[:target]) + 1)
        assert main_window.view._cmd["caret"] == target


def _image_fits_now(view):
    from juxt.viewer import _image_fits

    return _image_fits(view)


class TestZoomAtImageEdges:
    """Zooming at the cursor works at the edges and corners of the image too."""

    CORNERS = {"top-left": (1, 1), "top-right": (99, 1), "bottom-left": (1, 99), "bottom-right": (99, 99)}

    def _ctrl_wheel(self, view, vp_pt, up=True):
        from PySide6.QtGui import QWheelEvent

        pt = QPointF(vp_pt)
        view.wheelEvent(QWheelEvent(pt, view.viewport().mapToGlobal(pt), QPoint(0, 0),
                                    QPoint(0, 120 if up else -120), Qt.MouseButton.NoButton,
                                    Qt.KeyboardModifier.ControlModifier, Qt.ScrollPhase.NoScrollPhase, False))

    def _drift(self, view, vp_pt, steps=4):
        """Largest move, in viewport pixels, of the image point under the cursor."""
        worst = 0.0
        for _ in range(steps):
            before = view.mapToScene(vp_pt)
            self._ctrl_wheel(view, vp_pt)
            after = view.mapToScene(vp_pt)
            zoom = view.transform().m11()
            worst = max(worst, abs(after.x() - before.x()) * zoom, abs(after.y() - before.y()) * zoom)
        return worst

    @pytest.mark.parametrize("corner", list(CORNERS))
    def test_the_point_under_the_cursor_stays_at_every_corner(self, image_view, corner):
        v = image_view
        v.fit_image()
        vp_pt = v.mapFromScene(QPointF(*self.CORNERS[corner]))
        assert self._drift(v, vp_pt) <= 1.5

    @pytest.mark.parametrize("corner", list(CORNERS))
    def test_the_view_can_be_centred_on_a_corner(self, image_view, corner):
        v = image_view
        v.set_zoom(800)
        x, y = self.CORNERS[corner]
        v.centerOn(QPointF(x - 1, y - 1))
        centre = v.mapToScene(v.viewport().rect().center())
        assert (centre.x(), centre.y()) == pytest.approx((x - 1, y - 1), abs=0.5)

    def test_zooming_in_the_middle_is_unchanged(self, image_view):
        v = image_view
        v.fit_image()
        assert self._drift(v, v.mapFromScene(QPointF(50, 50))) <= 1.5

    def test_fit_still_fits_the_image_not_the_padded_scene(self, image_view):
        v = image_view
        v.fit_image()
        vp = v.viewport()
        assert v.transform().m11() == pytest.approx(min(vp.width(), vp.height()) / 100, rel=0.02)
        v.fit_width()
        assert v.transform().m11() == pytest.approx(vp.width() / 100, rel=0.02)
        centre = v.mapToScene(vp.rect().center())
        assert (centre.x(), centre.y()) == pytest.approx((50, 50), abs=1)

    def _centre(self, view):
        c = view.mapToScene(view.viewport().rect().center())
        return (c.x(), c.y())

    def test_a_view_that_is_not_fitted_starts_with_the_image_centred(self, image_view):
        v = image_view
        v.fit_off()
        v.reset_zoom()
        assert self._centre(v) == pytest.approx((50, 50), abs=1)

    def test_a_new_image_size_comes_up_centred_when_not_fitted(self, image_view):
        v = image_view
        v.fit_off()
        v.reset_zoom()
        v.pixmaps[(0, 0)] = QPixmap(1400, 1000)               # larger than the view, so Qt does not centre it
        v.pixmaps[(0, 0)].fill(QColor(10, 10, 10))
        v._refresh()
        assert self._centre(v) == pytest.approx((700, 500), abs=1)

    def test_a_grid_cell_gets_a_new_image_centred_too(self, image_view):
        v = image_view
        v._cmd_execute("grid sensor")
        if v._grid_widget is None:
            pytest.skip("grid view not available in this test environment")
        cell = v._grid_widget._cells[0]
        cell.fit_off()
        pm = QPixmap(1400, 1000)
        pm.fill(QColor(10, 10, 10))
        cell.set_pixmap(pm)
        c = cell.mapToScene(cell.viewport().rect().center())
        assert (c.x(), c.y()) == pytest.approx((700, 500), abs=1)

    def test_zoom_100_centres_an_image_that_fits(self, image_view):
        v = image_view
        v.fit_image()
        v.set_zoom(100)                                    # 100 px in an 800 x 600 view
        assert self._centre(v) == pytest.approx((50, 50), abs=1)
        v.set_zoom(300)
        assert self._centre(v) == pytest.approx((50, 50), abs=1)

    def test_a_zoom_command_keeps_the_middle_of_the_view(self, image_view):
        v = image_view
        v.set_zoom(1200)                                   # a 1200 px image in an 800 x 600 view
        v.centerOn(QPointF(30, 40))
        v.set_zoom(1000)
        assert self._centre(v) == pytest.approx((30, 40), abs=1)
        v.reset_zoom()
        assert self._centre(v) == pytest.approx((50, 50), abs=1)    # fits again: centred

    def test_zooming_out_with_the_wheel_recentres_the_image(self, image_view):
        v = image_view
        v.fit_image()
        corner = v.mapFromScene(QPointF(1, 1))
        for _ in range(5):                                 # to 2.6x: the image fits, the scene around it does not
            self._ctrl_wheel(v, corner, up=False)
        assert _image_fits_now(v) and self._centre(v) == pytest.approx((50, 50), abs=1)

    def test_the_crosshair_stays_on_the_image(self, image_view):
        from PySide6.QtGui import QImage, QPainter

        from juxt.viewer import _paint_crosshair

        v = image_view

        def drawn(scene_pt):
            img = QImage(v.viewport().size(), QImage.Format_ARGB32)
            img.fill(0)
            p = QPainter(img)
            _paint_crosshair(v, p, scene_pt)
            p.end()
            return any(img.pixel(x, y) >> 24 for x in range(img.width()) for y in range(0, img.height(), 3))

        v.fit_image()
        assert drawn(QPointF(50, 50))
        assert not drawn(QPointF(-20, 50))                  # in the scene's margin, off the image
        assert not drawn(QPointF(50, 150))

    def test_a_grid_cell_zooms_at_its_corners_too(self, image_view):
        v = image_view
        v._cmd_execute("grid sensor")
        if v._grid_widget is None:
            pytest.skip("grid view not available in this test environment")
        cell = v._grid_widget._cells[0]
        cell.fit_image()
        vp_pt = cell.mapFromScene(QPointF(1, 1))
        assert self._drift(cell, vp_pt) <= 1.5


class TestCrosshair:
    def _move(self, view, x, y):
        """Hover *view* at viewport point (x, y) without any button held."""
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent

        pt = QPointF(x, y)
        ev = QMouseEvent(QEvent.Type.MouseMove, pt, view.viewport().mapToGlobal(pt),
                         Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                         Qt.KeyboardModifier.NoModifier)
        view.mouseMoveEvent(ev)

    def test_command_toggles_and_sets(self, image_view):
        v = image_view
        assert v._crosshair is False
        v._cmd_execute("crosshair")
        assert v._crosshair is True
        assert v._flash_msg == "crosshair on"
        v._cmd_execute("crosshair")
        assert v._crosshair is False
        v._cmd_execute("crosshair on")
        v._cmd_execute("crosshair on")
        assert v._crosshair is True
        v._cmd_execute("crosshair off")
        assert v._crosshair is False

    def test_enter_on_bare_name_toggles(self, image_view, qtbot):
        """`:crosshair` + Enter toggles at once; no on/off prompt in between."""
        v = image_view
        qtbot.keyClicks(v, ":crosshair")
        qtbot.keyClick(v, Qt.Key_Return)
        assert v._cmd is None and v._crosshair is True
        qtbot.keyClicks(v, ":crosshair")
        qtbot.keyClick(v, Qt.Key_Return)
        assert v._cmd is None and v._crosshair is False

    def test_space_still_offers_on_off(self, image_view, qtbot):
        v = image_view
        qtbot.keyClicks(v, ":crosshair ")
        assert v._cmd["phase"] == "arg" and v._cmd["verb"] == "crosshair"
        qtbot.keyClicks(v, "of")
        qtbot.keyClick(v, Qt.Key_Return)
        assert v._crosshair is False

    def test_keybinding_toggles(self, viewer_config, mini_pixmaps, qtbot):
        from juxt.settings import _DEFAULT_KEYBINDINGS
        from juxt.viewer import MainWindow

        w = MainWindow(viewer_config, mini_pixmaps, watch=False,
                       keybindings=dict(_DEFAULT_KEYBINDINGS))
        qtbot.addWidget(w)
        mods = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
        qtbot.keyClick(w.view, Qt.Key_X, mods)
        assert w.view._crosshair is True
        qtbot.keyClick(w.view, Qt.Key_X, mods)
        assert w.view._crosshair is False

    def _fake_cursor(self, monkeypatch, view, x, y):
        """Pretend the mouse rests at viewport point (x, y) of *view*."""
        import juxt.viewer as viewer_mod

        gpos = view.viewport().mapToGlobal(QPoint(x, y))

        class _Cursor:
            @staticmethod
            def pos():
                return gpos

        monkeypatch.setattr(viewer_mod, "QCursor", _Cursor)

    def test_switching_on_puts_it_under_the_resting_cursor(self, image_view, monkeypatch):
        """On by key with the mouse still: drawn at once, not on the next move."""
        v = image_view
        self._fake_cursor(monkeypatch, v, 100, 120)
        v._cmd_execute("crosshair on")
        assert (v._cross_pos.x(), v._cross_pos.y()) == (100, 120)

    def test_resting_cursor_outside_shows_nothing(self, image_view, monkeypatch):
        v = image_view
        self._fake_cursor(monkeypatch, v, -50, 120)
        v._cmd_execute("crosshair on")
        assert v._cross_pos is None

    def test_resize_follows_the_resting_cursor(self, image_view, monkeypatch):
        """A sidebar opening moves the viewport under the cursor: the crosshair
        is re-read from the cursor rather than left at the old viewport point."""
        v = image_view
        v._cmd_execute("crosshair on")
        self._move(v, 100, 120)
        self._fake_cursor(monkeypatch, v, 40, 120)   # viewport moved right by 60
        v.resize(700, 600)
        assert (v._cross_pos.x(), v._cross_pos.y()) == (40, 120)

    def test_grid_resize_follows_the_resting_cursor(self, image_view, monkeypatch):
        v = image_view
        v._cmd_execute("crosshair on")
        v._cmd_execute("grid sensor")
        grid = v._grid_widget
        grid.resize(800, 600)
        grid.show()
        cells = grid._cells
        gpos = cells[1].viewport().mapToGlobal(QPoint(30, 40))
        self._fake_cursor(monkeypatch, cells[1], 30, 40)
        grid.resize(700, 600)   # the right pane moves left under the cursor
        src = cells[0]._cross_src
        assert src is not None and src[0] is cells[1]
        assert src[1] == cells[1].viewport().mapFromGlobal(gpos)
        assert src[1] != QPoint(30, 40)

    def test_invalid_argument_leaves_state(self, image_view):
        v = image_view
        v._cmd_execute("crosshair maybe")
        assert v._crosshair is False
        assert "invalid argument" in v._flash_msg

    def test_listed_and_bound_by_default(self):
        from juxt.settings import _DEFAULT_KEYBINDINGS
        from juxt.viewer import _CMD_ARGS, _COMMAND_HELP, _COMMANDS

        assert "crosshair" in _COMMANDS and "crosshair" in _COMMAND_HELP
        assert "crosshair-off" not in _COMMANDS
        assert _CMD_ARGS["crosshair"] == ["on", "off"]
        assert _DEFAULT_KEYBINDINGS["Ctrl+Shift+X"] == "crosshair"

    def test_hover_tracks_only_while_on(self, image_view):
        v = image_view
        self._move(v, 100, 120)
        assert v._cross_pos is None
        v._cmd_execute("crosshair on")
        self._move(v, 100, 120)
        assert (v._cross_pos.x(), v._cross_pos.y()) == (100, 120)
        v._cmd_execute("crosshair off")
        assert v._cross_pos is None

    def test_cursor_is_a_cross_while_on(self, image_view):
        v = image_view
        v._cmd_execute("crosshair on")
        assert v.viewport().cursor().shape() == Qt.CursorShape.CrossCursor
        v._cmd_execute("crosshair off")
        assert v.viewport().cursor().shape() == Qt.CursorShape.OpenHandCursor

    def test_lines_span_the_image(self, image_view):
        """Lines run through the cursor to the image edges, and stop there."""
        v = image_view
        v.fit_image()
        v._cmd_execute("crosshair on")
        img = v.mapFromScene(v._image_rect()).boundingRect()
        cx, cy = img.center().x(), img.center().y()
        self._move(v, cx, cy)
        shot = v.viewport().grab().toImage()
        # Far from the cursor, near the image edges, on each line.
        on_v = shot.pixelColor(cx, img.top() + 2)
        on_h = shot.pixelColor(img.left() + 2, cy)
        plain = shot.pixelColor(cx + 15, cy + 15)
        assert on_v.lightness() < plain.lightness() - 30
        assert on_h.lightness() < plain.lightness() - 30
        # Beyond the image edge the canvas is left alone.
        assert img.left() > 10   # the fitted square leaves a canvas margin
        assert shot.pixelColor(img.left() - 5, cy) == shot.pixelColor(img.left() - 5, cy + 15)

    def test_no_lines_off_the_image(self, image_view):
        v = image_view
        v.fit_image()
        v._cmd_execute("crosshair on")
        self._move(v, 2, 2)   # canvas margin left of the fitted square
        before = v.viewport().grab().toImage()
        v._cmd_execute("crosshair off")
        after = v.viewport().grab().toImage()
        assert before == after

    def test_grid_panes_share_the_hover_point(self, image_view):
        v = image_view
        v._cmd_execute("crosshair on")
        v._cmd_execute("grid sensor")
        cells = v._grid_widget._cells
        assert len(cells) == 2 and all(c._crosshair for c in cells)
        cells[0].hovered.emit(cells[0].viewport().rect().center())
        assert all(c._cross_src is not None and c._cross_src[0] is cells[0]
                   for c in cells)
        cells[0].hovered.emit(None)
        assert all(c._cross_src is None for c in cells)

    def test_toggle_reaches_an_open_grid(self, image_view):
        v = image_view
        v._cmd_execute("grid sensor")
        v._cmd_execute("crosshair on")
        assert all(c._crosshair for c in v._grid_widget._cells)
        v._cmd_execute("crosshair off")
        assert not any(c._crosshair for c in v._grid_widget._cells)


class TestSidebarAxisKeys:
    def _text(self, view, qtbot):
        from juxt.viewer import InfoPanel

        panel = InfoPanel()
        qtbot.addWidget(panel)
        panel.refresh(view)
        return panel.toPlainText()

    def test_header_shows_the_axis_letter(self, image_view, qtbot):
        text = self._text(image_view, qtbot)
        for ch, i in image_view.key_to_axis.items():
            assert f"{image_view.axis_names[i]} ({ch})" in text

    def test_seek_mode_shows_no_letters(self, image_view, qtbot):
        image_view._cmd_execute("mode seek")
        text = self._text(image_view, qtbot)
        for ch, i in image_view.key_to_axis.items():
            assert f"{image_view.axis_names[i]} ({ch})" not in text

    def test_change_key_moves_the_letter(self, image_view, qtbot):
        name = image_view.axis_names[0]
        image_view._cmd_execute(f"change-key {name} x")
        assert f"{name} (x)" in self._text(image_view, qtbot)


class TestZeroKeyFits:
    def test_zero_fits_after_zooming(self, image_view, qtbot):
        v = image_view
        v._cmd_execute("zoom 300")
        assert v._fit is None
        qtbot.keyClick(v, Qt.Key.Key_0)
        assert v._fit == "image"
        img = v.mapFromScene(v._image_rect()).boundingRect()
        assert img.height() <= v.viewport().height() + 1

    def test_zero_fits_every_grid_pane(self, image_view, qtbot):
        v = image_view
        v._cmd_execute("grid sensor")
        v._cmd_execute("zoom 300")
        qtbot.keyClick(v, Qt.Key.Key_0)
        assert all(c._fit == "image" for c in v._grid_widget._cells)


class TestGraphReadout:
    """:graph-add, :graph-range and the value readout (single view; images are 100x100)."""

    def _vp(self, view, x, y):
        """Viewport point of the image pixel (x, y)."""
        return view.mapFromScene(QPointF(x, y))

    def _event(self, view, kind, x, y, button=Qt.MouseButton.NoButton):
        from PySide6.QtGui import QMouseEvent

        pt = QPointF(self._vp(view, x, y))
        return QMouseEvent(kind, pt, view.viewport().mapToGlobal(pt), button, button,
                           Qt.KeyboardModifier.NoModifier)

    def _hover(self, view, x, y):
        view.mouseMoveEvent(self._event(view, QEvent.Type.MouseMove, x, y))

    def _click(self, view, x, y, button=Qt.MouseButton.LeftButton):
        view.mousePressEvent(self._event(view, QEvent.Type.MouseButtonPress, x, y, button))

    def _place(self, view, p0=(10, 90), p1=(90, 10)):
        view._cmd_execute("graph-add")
        self._click(view, *p0)
        self._click(view, *p1)

    def test_commands_are_listed_and_helped(self):
        from juxt.viewer import _CMD_ARGS, _COMMAND_HELP, _COMMANDS, _GRAPH_VERBS

        for verb in _GRAPH_VERBS:
            assert verb in _COMMAND_HELP, verb
        assert _GRAPH_VERBS <= set(_COMMANDS) and "remove-graph" in _CMD_ARGS
        assert _CMD_ARGS["graph-share"] == ["on", "off"]

    def test_two_clicks_place_a_graph_without_panning(self, image_view):
        v = image_view
        v._cmd_execute("graph-add")
        assert v._graph_pending == []
        self._click(v, 10, 90)
        assert v._graph_pending == [pytest.approx((10, 90), abs=1)]
        self._click(v, 90, 10)
        assert v._graph_pending is None
        g = v._graph_set().current()
        assert g.name == "G1"
        assert g.p0 == pytest.approx((10, 90), abs=1) and g.p1 == pytest.approx((90, 10), abs=1)
        assert "added G1" in v._flash_msg

    def test_click_outside_the_image_is_refused(self, image_view):
        v = image_view
        v._cmd_execute("graph-add")
        self._click(v, -50, 20)
        assert v._graph_pending == [] and "inside" in v._flash_msg

    def test_corners_on_one_line_add_nothing(self, image_view):
        v = image_view
        self._place(v, (10, 50), (10, 20))
        assert not v._graph_set() and v._graph_pending is None
        assert "not added" in v._flash_msg

    def test_escape_cancels(self, image_view, qtbot):
        v = image_view
        v._cmd_execute("graph-add")
        self._click(v, 10, 90)
        qtbot.keyClick(v, Qt.Key_Escape)
        assert v._graph_pending is None and not v._graph_set()

    def test_enter_takes_the_cursor_position(self, image_view, qtbot):
        v = image_view
        v._cmd_execute("graph-add")
        self._hover(v, 20, 80)
        qtbot.keyClick(v, Qt.Key_Return)
        assert v._graph_pending == [pytest.approx((20, 80), abs=1)]

    def test_command_mode_still_works_while_placing(self, image_view, qtbot):
        v = image_view
        v._cmd_execute("graph-add")
        qtbot.keyClicks(v, ":")
        assert v._cmd is not None and v._graph_pending == []

    def test_readout_in_data_coordinates_with_a_log_axis(self, image_view):
        v = image_view
        self._place(v)
        v._cmd_execute("graph-range 0 100 1e-3 10 ylog")
        self._hover(v, 50, 50)               # the centre of the plot area
        g, (x, y) = v._graph_readout()
        assert x == pytest.approx(50, abs=1.5) and y == pytest.approx(0.1, rel=0.2)
        self._hover(v, 10, 90)               # the (0, 0) corner
        _, (x, y) = v._graph_readout()
        assert x == pytest.approx(0, abs=1.5) and y == pytest.approx(1e-3, rel=0.2)

    def test_nothing_is_read_outside_the_graph_area(self, image_view):
        v = image_view
        self._place(v)
        self._hover(v, 50, 50)
        assert v._graph_readout() is not None
        self._hover(v, 95, 50)
        assert v._graph_readout() is None

    def test_readout_is_none_off_the_image_or_without_graphs(self, image_view):
        v = image_view
        self._hover(v, 50, 50)
        assert v._graph_readout() is None
        self._place(v)
        self._hover(v, 500, 50)
        assert v._graph_readout() is None

    def test_bad_range_changes_nothing_and_says_so(self, image_view):
        v = image_view
        self._place(v)
        v._cmd_execute("graph-range 1 2 3")
        assert "expected" in v._flash_msg and not v._graph_set().current().calibrated
        v._cmd_execute("graph-range 0 10 0 10 xlog")
        assert "log axis" in v._flash_msg

    def test_graphs_are_shared_across_the_pattern_by_default(self, image_view):
        v = image_view
        self._place(v)
        v.pos = [1, 1]
        v._refresh()
        assert v._graph_set() is not None and v._graph_set().current().name == "G1"

    def test_unshared_graphs_belong_to_one_image(self, image_view):
        v = image_view
        self._place(v)
        v._cmd_execute("graph-share off")
        assert v._graph_set().current().name == "G1"       # the image on show keeps it
        v.pos = [1, 1]
        v._refresh()
        assert not v._graph_set()
        self._place(v, (20, 80), (60, 40))
        v.pos = [0, 0]
        v._refresh()
        assert v._graph_set().current().p0 == pytest.approx((10, 90), abs=1)

    def test_select_cycles_and_remove_drops(self, image_view):
        v = image_view
        self._place(v)
        self._place(v, (20, 80), (40, 60))
        gs = v._graph_set()
        assert gs.current().name == "G2"
        v._cmd_execute("graph-select")
        assert gs.current().name == "G1"
        v._cmd_execute("graph-select g2")
        assert gs.current().name == "G2"
        v._cmd_execute("remove-graph g1")
        assert [g.name for g in gs.graphs] == ["G2"]
        v._cmd_execute("remove-graph")
        assert not v._graph_set()

    def test_range_can_name_a_graph_and_numbers_are_not_names(self, image_view):
        v = image_view
        self._place(v)
        self._place(v, (20, 80), (40, 60))
        v._cmd_execute("graph-range g1 1 2 3 4")
        a, b = v._graph_set().graphs
        assert a.x.hi == 2 and b.x.hi == 1.0      # the first number is not a name

    def test_middle_click_copies_the_values(self, image_view):
        v = image_view
        self._place(v)
        v._cmd_execute("graph-range 0 100 0 100")
        self._hover(v, 50, 50)
        self._click(v, 50, 50, Qt.MouseButton.MiddleButton)
        x, y = QApplication.clipboard().text().split("\t")
        assert float(x) == pytest.approx(50, abs=1.5) and float(y) == pytest.approx(50, abs=1.5)

    def test_readout_goes_to_the_corner_unless_told_otherwise(self, image_view):
        v = image_view
        assert v._graph_readout_mode == "corner"
        v._cmd_execute("graph-coord-loc cursor")
        assert v._graph_readout_mode == "cursor"
        v._cmd_execute("graph-coord-loc")          # bare: toggle
        assert v._graph_readout_mode == "corner"
        v._cmd_execute("graph-coord-loc middle")
        assert v._graph_readout_mode == "corner" and "invalid" in v._flash_msg

    def test_the_value_box_command_is_graph_coord_loc(self, image_view):
        from juxt.viewer import _COMMANDS
        v = image_view
        assert "graph-coord-loc" in _COMMANDS and "graph-readout" not in _COMMANDS
        v._cmd_execute("graph-readout cursor")             # the old name does nothing now
        assert v._graph_readout_mode == "corner"
        v._cmd_execute("graph-coord-loc cursor")
        assert v._graph_readout_mode == "cursor"

    def test_loupe_toggles(self, image_view):
        v = image_view
        assert v._graph_loupe is True
        v._cmd_execute("graph-loupe off")
        assert v._graph_loupe is False
        v._cmd_execute("graph-loupe")
        assert v._graph_loupe is True

    @pytest.mark.parametrize("mode", ["corner", "cursor"])
    @pytest.mark.parametrize("loupe", ["on", "off"])
    def test_painting_does_not_fail(self, image_view, mode, loupe):
        """Render the view while placing and while reading, in every combination."""
        v = image_view
        v._cmd_execute(f"graph-coord-loc {mode}")
        v._cmd_execute(f"graph-loupe {loupe}")
        v._cmd_execute("graph-add")
        self._hover(v, 5, 5)                     # the loupe reaches past the image edge
        assert not v.grab().isNull()
        self._click(v, 10, 90)
        self._hover(v, 95, 95)
        assert not v.grab().isNull()
        self._click(v, 90, 10)
        self._hover(v, 50, 50)
        assert v._graph_readout() is not None and not v.grab().isNull()

    def test_commands_were_renamed(self):
        from juxt.viewer import _COMMANDS

        assert "graph-add" in _COMMANDS and "add-graph" not in _COMMANDS
        assert {"graph-clear", "graph-outline", "graph-labels"} <= set(_COMMANDS)
        assert "graph-show" not in _COMMANDS

    def test_nothing_is_drawn_by_default(self, image_view):
        v = image_view
        before = v.viewport().grab().toImage()
        self._place(v)
        self._hover(v, 2, 2)                              # outside the graph: no readout either
        assert (v._graph_outline, v._graph_labels, v._graph_readout_on) == (False, False, True)
        assert v.viewport().grab().toImage() == before    # no rectangle, no label, no corner dot

    def test_readout_still_shows_with_the_outline_off(self, image_view):
        v = image_view
        self._place(v)
        quiet = v.viewport().grab().toImage()
        self._hover(v, 50, 50)
        assert v._graph_readout() is not None
        assert v.viewport().grab().toImage() != quiet

    def test_outline_and_labels_are_separate_switches(self, image_view):
        v = image_view
        self._place(v)
        self._hover(v, 2, 2)
        bare = v.viewport().grab().toImage()
        v._cmd_execute("graph-outline on")
        outlined = v.viewport().grab().toImage()
        assert outlined != bare
        v._cmd_execute("graph-labels on")
        assert v.viewport().grab().toImage() != outlined
        v._cmd_execute("graph-outline off")                # labels hang on the outline
        assert v.viewport().grab().toImage() == bare
        v._cmd_execute("graph-labels")                     # bare toggles
        assert v._graph_labels is False

    def test_readout_can_be_hidden(self, image_view):
        v = image_view
        self._place(v)
        self._hover(v, 50, 50)
        shown = v.viewport().grab().toImage()
        v._cmd_execute("graph-coord-loc off")
        assert v.viewport().grab().toImage() != shown and "off" in v._flash_msg
        v._cmd_execute("graph-coord-loc")                    # bare brings it back, in the same place
        assert v._graph_readout_on and v._graph_readout_mode == "corner"
        v._cmd_execute("graph-coord-loc")                    # then toggles the position
        assert v._graph_readout_mode == "cursor"
        v._cmd_execute("graph-coord-loc off")
        v._cmd_execute("graph-coord-loc corner")             # a position also switches it on
        assert v._graph_readout_on and v._graph_readout_mode == "corner"
        v._cmd_execute("graph-coord-loc bogus")
        assert "invalid" in v._flash_msg

    def test_graph_clear_removes_the_graphs_of_this_set(self, image_view):
        v = image_view
        self._place(v)
        self._place(v, (20, 80), (80, 20))
        assert len(v._graph_set().graphs) == 2
        v._cmd_execute("graph-clear")
        assert not v._graph_set() and "cleared 2 graphs" in v._flash_msg
        v._cmd_execute("graph-clear")
        assert "no graphs to clear" in v._flash_msg
        self._place(v)                                     # numbering starts afresh
        assert v._graph_set().current().name == "G1"

    def test_graph_clear_all_reaches_every_image(self, image_view):
        v = image_view
        v._cmd_execute("graph-share off")
        self._place(v)
        v.pos[0] = 1
        v._refresh()
        self._place(v)
        v._cmd_execute("graph-clear")                      # only this image
        assert not v._graph_set()
        v.pos[0] = 0
        v._refresh()
        assert v._graph_set()
        v._cmd_execute("graph-clear all")
        assert not v._graph_set() and "cleared 1 graph" in v._flash_msg

    def test_the_loupe_slides_smoothly_between_pixels(self, image_view):
        from PySide6.QtGui import QColor, QImage, QPainter, QPixmap

        from juxt.viewer import _paint_loupe

        pm = QPixmap(100, 100)
        pm.fill(QColor(255, 255, 255))
        p = QPainter(pm)
        p.fillRect(60, 0, 40, 100, QColor(0, 0, 0))           # a vertical edge at x = 60
        p.end()

        def shot(x):
            img = QImage(300, 300, QImage.Format_RGB32)
            img.fill(QColor(200, 200, 200))
            painter = QPainter(img)
            _paint_loupe(image_view, painter, pm, QPointF(x, 50), QPoint(150, 150))
            painter.end()
            return img

        a, b, c = shot(50.0), shot(50.2), shot(50.4)
        assert a != b and b != c                              # sub-pixel moves show
        assert shot(50.2) == shot(50.2)                       # and are repeatable

    def test_dialog_tokens_round_trip_through_apply_range(self, image_view, qtbot):
        from juxt.dialogs import GraphRangeDialog
        from juxt.graphs import apply_range

        v = image_view
        self._place(v)
        g = v._graph_set().current()
        dlg = GraphRangeDialog(g)
        qtbot.addWidget(dlg)
        dlg._edits[0].setText("1"); dlg._edits[1].setText("1000")
        dlg._edits[2].setText("-5"); dlg._edits[3].setText("5")
        dlg._logs[0].setChecked(True)
        apply_range(g, dlg.tokens())
        assert (g.x.lo, g.x.hi, g.x.log, g.y.lo, g.y.hi, g.y.log) == (1, 1000, True, -5, 5, False)


class TestGraphDetect:
    """:graph-detect offers the plot areas of the image on show as graphs."""

    PLOTS = ((60, 20, 460, 170), (60, 220, 460, 370))

    def _pixmap(self, width=503, height=399, transparent=False):
        """Two stacked plots (axis lines and ticks); an odd width exercises the row padding."""
        from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

        pm = QPixmap(width, height)
        pm.fill(Qt.transparent if transparent else QColor(252, 252, 251))
        painter = QPainter(pm)
        painter.setPen(QPen(QColor(0, 0, 0), 2))                 # black: invisible on a black flatten
        for l, t, r, b in self.PLOTS:
            painter.drawLine(l, t, l, b)
            painter.drawLine(l, b, r, b)
            for x in range(l + 50, r, 50):
                painter.drawLine(x, b + 2, x, b + 7)
            for y in range(b - 40, t, -40):
                painter.drawLine(l - 7, y, l - 2, y)
        painter.end()
        return pm

    def _view(self, viewer_config, qtbot, pm):
        from juxt.viewer import ImageView

        v = ImageView(viewer_config, {(i, j): pm for i in range(2) for j in range(2)})
        qtbot.addWidget(v)
        v.resize(800, 600)
        v.show()
        return v

    @pytest.fixture
    def plot_view(self, viewer_config, qtbot):
        return self._view(viewer_config, qtbot, self._pixmap())

    def test_command_is_registered(self):
        from juxt.viewer import _COMMAND_HELP, _COMMANDS

        assert "graph-detect" in _COMMANDS and "graph-detect" in _COMMAND_HELP

    def test_both_plots_are_offered_top_to_bottom(self, plot_view):
        v = plot_view
        v._cmd_execute("graph-detect")
        cand = v._graph_cand
        assert len(cand) == 2 and all(c[4] for c in cand)
        for c, (l, t, r, b) in zip(cand, self.PLOTS):
            assert c[:4] == pytest.approx([l, t, r, b], abs=2)
        assert "2 graphs found" in v._flash_msg and not v._graph_set()
        assert v._graph_active()

    def test_enter_adds_them_as_graphs(self, plot_view, qtbot):
        v = plot_view
        v._cmd_execute("graph-detect")
        qtbot.keyClick(v, Qt.Key_Return)
        gs = v._graph_set()
        assert [g.name for g in gs.graphs] == ["G1", "G2"]
        l, t, r, b = self.PLOTS[0]
        assert gs.graphs[0].p0 == pytest.approx((l, b), abs=2)     # the (0,0) corner is bottom left
        assert gs.graphs[0].p1 == pytest.approx((r, t), abs=2)
        assert v._graph_cand is None and "added G1, G2" in v._flash_msg

    def test_digits_toggle_a_candidate(self, plot_view, qtbot):
        v = plot_view
        v._cmd_execute("graph-detect")
        qtbot.keyClick(v, Qt.Key_2)
        assert [c[4] for c in v._graph_cand] == [True, False]
        qtbot.keyClick(v, Qt.Key_Return)
        assert [g.name for g in v._graph_set().graphs] == ["G1"]
        assert v._graph_set().graphs[0].p1 == pytest.approx((460, 20), abs=2)

    def test_switching_everything_off_adds_nothing(self, plot_view, qtbot):
        v = plot_view
        v._cmd_execute("graph-detect")
        qtbot.keyClick(v, Qt.Key_1)
        qtbot.keyClick(v, Qt.Key_2)
        qtbot.keyClick(v, Qt.Key_Return)
        assert not v._graph_set() and "no candidate" in v._flash_msg

    def test_escape_dismisses(self, plot_view, qtbot):
        v = plot_view
        v._cmd_execute("graph-detect")
        qtbot.keyClick(v, Qt.Key_Escape)
        assert v._graph_cand is None and not v._graph_set()

    def test_a_graph_already_marked_is_not_offered_again(self, plot_view):
        v = plot_view
        l, t, r, b = self.PLOTS[0]
        v._graph_set(create=True).add((l + 0.5, b + 0.5), (r + 0.5, t + 0.5))
        v._cmd_execute("graph-detect")
        assert len(v._graph_cand) == 1 and "1 already marked" in v._flash_msg
        v._cmd_execute("graph-detect")                              # nothing new left after accepting
        v._graph_accept_candidates()
        v._cmd_execute("graph-detect")
        assert v._graph_cand is None and "no new graph" in v._flash_msg

    def test_a_blank_image_finds_nothing(self, image_view):
        v = image_view
        v._cmd_execute("graph-detect")
        assert v._graph_cand is None and "no graph found" in v._flash_msg

    def test_candidates_are_dropped_with_the_image(self, plot_view):
        v = plot_view
        v._cmd_execute("graph-detect")
        v.pos[0] = 1
        v._refresh()
        assert v._graph_candidates() is None and not v._graph_active()

    def test_a_transparent_background_counts_as_white(self, viewer_config, qtbot):
        v = self._view(viewer_config, qtbot, self._pixmap(transparent=True))
        v._cmd_execute("graph-detect")
        assert len(v._graph_cand) == 2

    def test_candidates_are_painted(self, plot_view):
        v = plot_view
        before = v.viewport().grab().toImage()
        v._cmd_execute("graph-detect")
        assert v.viewport().grab().toImage() != before

    def test_the_hint_returns_after_a_toggle(self, plot_view, qtbot):
        v = plot_view
        v._cmd_execute("graph-detect")
        qtbot.keyClick(v, Qt.Key_2)
        assert "candidate 2 off" in v._flash_msg
        v._clear_flash()                                     # the short message times out
        assert "Enter adds" in v._flash_msg and "(off: 2)" in v._flash_msg
        qtbot.keyClick(v, Qt.Key_2)
        v._clear_flash()
        assert "(off" not in v._flash_msg

    def test_no_hint_once_the_candidates_are_gone(self, plot_view, qtbot):
        v = plot_view
        v._cmd_execute("graph-detect")
        qtbot.keyClick(v, Qt.Key_Escape)
        v._clear_flash()
        assert not v._flash_msg

    def test_grid_view_is_refused(self, plot_view):
        v = plot_view
        v._cmd_execute("grid sensor")
        if v._grid_widget is None:
            pytest.skip("grid view not available in this test environment")
        v._cmd_execute("graph-detect")
        assert "grid view" in v._flash_msg and v._graph_cand is None


class TestGraphTargetHighlight:
    """The graph a typed :graph-range / :graph-select / :remove-graph would act on."""

    def _two(self, v):
        v._graph_set(create=True).add((10, 90), (40, 60))
        v._graph_set().add((50, 50), (90, 10))       # G2, selected
        return v._graph_set()

    def _typing(self, v, verb, query):
        v._cmd = {"phase": "arg", "verb": verb, "query": query, "cursor": 0}

    def test_no_prompt_no_target(self, image_view):
        self._two(image_view)
        assert image_view._graph_cmd_target() is None

    def test_bare_prompt_targets_the_selected_graph_and_select_the_next(self, image_view):
        v = image_view
        gs = self._two(v)
        self._typing(v, "graph-range", "")
        assert v._graph_cmd_target() is gs.graphs[1]
        self._typing(v, "remove-graph", "")
        assert v._graph_cmd_target() is gs.graphs[1]
        self._typing(v, "graph-select", "")
        assert v._graph_cmd_target() is gs.graphs[0]        # wraps to the next

    def test_a_typed_name_is_the_target_as_soon_as_it_is_complete(self, image_view):
        v = image_view
        gs = self._two(v)
        for q in ("G1", "g1", "G1 ", "G1 0 10"):
            self._typing(v, "graph-range", q)
            assert v._graph_cmd_target() is gs.graphs[0], q
        self._typing(v, "graph-range", "G")
        assert v._graph_cmd_target() is None                 # half a name: nothing yet
        self._typing(v, "graph-range", "G9")
        assert v._graph_cmd_target() is None                 # no such graph

    def test_numbers_are_data_values_for_range_but_indices_for_the_others(self, image_view):
        v = image_view
        gs = self._two(v)
        self._typing(v, "graph-range", "1 2 3 4")
        assert v._graph_cmd_target() is gs.graphs[1]          # the selected graph
        self._typing(v, "graph-range", "xlog")
        assert v._graph_cmd_target() is gs.graphs[1]
        self._typing(v, "remove-graph", "1")
        assert v._graph_cmd_target() is gs.graphs[0]

    def test_other_commands_have_no_target(self, image_view):
        v = image_view
        self._two(v)
        self._typing(v, "crosshair", "")
        assert v._graph_cmd_target() is None

    def test_typing_repaints_and_the_highlight_renders(self, image_view, qtbot):
        v = image_view
        self._two(v)
        qtbot.keyClicks(v, ":graph-range g1 ")
        assert v._cmd["verb"] == "graph-range" and v._graph_cmd_target() is v._graph_set().graphs[0]
        assert not v.grab().isNull()
        qtbot.keyClick(v, Qt.Key_Escape)
        assert v._cmd is None and v._graph_cmd_target() is None


class TestGraphPersistence:
    @pytest.fixture
    def make(self, viewer_config, mini_pixmaps, qtbot, tmp_path):
        from juxt.viewer import ImageView

        def _make(config=None, **kw):
            v = ImageView(config or viewer_config, mini_pixmaps, graphs_dir=tmp_path / "g",
                          watch=False, **kw)
            qtbot.addWidget(v)
            v.resize(800, 600)
            v.show()
            return v
        return _make

    def _graph(self, v):
        v._graph_set(create=True).add((10, 90), (90, 10))
        v._cmd_execute("graph-range 0 100 1e-3 10 ylog")

    def test_graphs_come_back_in_a_new_session_of_the_same_pattern(self, make):
        a = make()
        self._graph(a)
        b = make()
        g = b._graph_set().current()
        assert g.p0 == (10, 90) and g.x.hi == 100 and g.y.log and g.y.lo == 1e-3

    def test_another_pattern_starts_empty(self, make, viewer_config):
        import dataclasses
        self._graph(make())
        other = dataclasses.replace(viewer_config, template="other/{sensor}_{date}.png")
        assert not make(other)._graph_set()

    def test_every_change_is_saved(self, make, tmp_path):
        v = make()
        assert not (tmp_path / "g").exists()                 # nothing to keep yet
        self._graph(v)
        v._cmd_execute("graph-select")
        v._cmd_execute("remove-graph")
        assert not make()._graph_set()

    def test_persist_off_writes_and_reads_nothing(self, make, tmp_path):
        v = make()
        self._graph(v)
        v._cmd_execute("graph-persist off")
        v._cmd_execute("remove-graph")
        assert make()._graph_set().current() is not None      # the file still has the old state
        v._cmd_execute("graph-persist on")                    # switching on writes the current state
        assert not make()._graph_set()

    def test_unshared_graphs_come_back_on_their_own_image(self, make):
        v = make()
        v._cmd_execute("graph-share off")
        self._graph(v)
        b = make()
        assert b._graph_set().current() is not None
        b.pos = [1, 1]
        b._refresh()
        assert not b._graph_set()

    def test_no_graphs_dir_means_no_files(self, image_view, tmp_path):
        self._graph(image_view)
        image_view._cmd_execute("graph-persist")
        assert "not kept" in image_view._flash_msg

    def test_a_corrupt_file_is_ignored(self, make, tmp_path):
        self._graph(make())
        for f in (tmp_path / "g").iterdir():
            f.write_text("version: 1\nsets: [oops")
        assert not make()._graph_set()

    def test_save_and_load_a_file_keep_the_case_of_the_path(self, make, tmp_path):
        v = make()
        self._graph(v)
        path = tmp_path / "MixedCase" / "My.Graphs.yaml"
        path.parent.mkdir()
        v._cmd_execute(f"graph-save {path}")
        assert path.exists() and "saved" in v._flash_msg
        w = make()
        w._cmd_execute("remove-graph")
        assert not w._graph_set()
        w._cmd_execute(f"graph-load {path}")
        assert w._graph_set().current().y.log and "loaded 1 graph" in w._flash_msg

    def test_a_bad_file_keeps_the_current_graphs(self, make, tmp_path):
        v = make()
        self._graph(v)
        path = tmp_path / "bad.yaml"
        path.write_text("nonsense: 1")
        v._cmd_execute(f"graph-load {path}")
        assert "could not load" in v._flash_msg and v._graph_set().current() is not None

    def test_a_file_whose_images_are_gone_loads_nothing(self, make, tmp_path):
        v = make()
        v._cmd_execute("graph-share off")
        self._graph(v)
        path = tmp_path / "g.yaml"
        v._cmd_execute(f"graph-save {path}")
        text = path.read_text().replace("sensor: A", "sensor: gone")
        path.write_text(text)
        v._cmd_execute(f"graph-load {path}")
        assert "fit this pattern" in v._flash_msg and v._graph_set().current() is not None

    def test_save_with_no_graphs_says_so(self, make, tmp_path):
        v = make()
        v._cmd_execute(f"graph-save {tmp_path / 'x.yaml'}")
        assert "no graphs" in v._flash_msg and not (tmp_path / "x.yaml").exists()

    def test_commands_are_registered(self):
        from juxt.viewer import _CMD_ARGS, _COMMAND_HELP, _COMMANDS, _FREE_TEXT_ARGS
        for verb in ("graph-save", "graph-load", "graph-persist"):
            assert verb in _COMMANDS and verb in _COMMAND_HELP and verb in _CMD_ARGS
        assert {"graph-save", "graph-load"} <= _FREE_TEXT_ARGS
