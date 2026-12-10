"""Several templates in one session: axes that only some plot types have.

The templates are discovered one by one and their axes unioned, so an axis a
template does not use is *inert* while that template is current - every
position along it resolves to the same file - rather than punching holes into
the hypercube.  See the `templates` section of docs/configuration.md.
"""
from __future__ import annotations

import argparse

import pytest

from juxt.config import Config, _auto_keys, dump_config, load_config
from juxt.detect import axes_from_templates, label_templates
from juxt.loader import coord_jobs

from conftest import make_png


# ---------------------------------------------------------------------------
# Fixtures: a tree whose plot types vary over different parameters
# ---------------------------------------------------------------------------

BANDS = ["L", "X"]
DATES = ["2015-07-15", "2016-01-15"]
POLS = ["H", "V"]
METRICS = ["pearson", "spearman"]


@pytest.fixture
def plot_tree(tmp_path):
    """snapshot (date, pol), median (neither) and corr (metric), over bands."""
    for band in BANDS:
        for date in DATES:
            for pol in POLS:
                p = tmp_path / "snapshot" / date / pol / f"{band}.png"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(make_png())
        (tmp_path / "median").mkdir(exist_ok=True)
        (tmp_path / "median" / f"{band}.png").write_bytes(make_png())
        for metric in METRICS:
            p = tmp_path / "corr" / metric / f"{band}.png"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(make_png())
    return tmp_path


@pytest.fixture
def templates(plot_tree):
    root = plot_tree.as_posix()
    return {
        "snapshot": f"{root}/snapshot/{{date}}/{{pol}}/{{band}}.png",
        "median": f"{root}/median/{{band}}.png",
        "corr": f"{root}/corr/{{metric}}/{{band}}.png",
    }


@pytest.fixture
def multi_config(templates):
    resolved, axes = axes_from_templates(templates)
    all_axes = {"template": list(templates), **axes}
    return Config(template=resolved["snapshot"], axes=all_axes, keys=_auto_keys(all_axes),
                  templates=resolved, template_axis="template")


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------

class TestLabelTemplates:
    def test_the_differing_literal_segment_is_the_label(self):
        assert label_templates([
            "out/snapshot/{date}/{pol}/{band}_{h}.png",
            "out/median-matrix/{band}_{h}.png",
            "out/corr-e5l/{metric}/{band}_{h}.png",
        ]) == ["snapshot", "median-matrix", "corr-e5l"]

    def test_placeholder_only_difference_falls_back_to_the_position(self):
        """Nothing literal tells these apart, so the label cannot come from the path."""
        assert label_templates(["r/{x}/p.png", "r/{y}/p.png"]) == ["template_1", "template_2"]

    def test_colliding_labels_are_numbered(self):
        labels = label_templates(["a/{x}/p.png", "a/{y}/p.png", "b/p.png"])
        assert len(set(labels)) == 3

    def test_a_single_template_is_labelled_by_its_file(self):
        assert label_templates(["out/snapshot/{band}.png"]) == ["{band}"]


# ---------------------------------------------------------------------------
# Discovery and merging
# ---------------------------------------------------------------------------

class TestAxesFromTemplates:
    def test_axes_are_unioned_over_the_templates(self, templates):
        _, axes = axes_from_templates(templates)
        assert axes == {"date": DATES, "pol": POLS, "band": BANDS, "metric": METRICS}

    def test_every_template_is_resolved(self, templates):
        resolved, _ = axes_from_templates(templates)
        assert set(resolved) == set(templates)

    def test_a_pin_only_applies_where_the_placeholder_exists(self, templates):
        """`--band L` narrows every template; `--metric pearson` only `corr`."""
        _, axes = axes_from_templates(templates, pinned={"metric": ["pearson"]})
        assert axes["metric"] == ["pearson"]
        assert axes["band"] == BANDS      # the other templates are untouched

    def test_a_pin_no_template_has_is_an_error(self, templates):
        with pytest.raises(ValueError, match="no template has a placeholder"):
            axes_from_templates(templates, pinned={"sensor": ["A"]})

    def test_a_template_without_files_is_dropped_with_a_warning(self, templates, tmp_path,
                                                                capsys):
        """One plot type missing must not cost the others: it is dropped."""
        templates["empty"] = (tmp_path / "nope" / "{band}.png").as_posix()
        resolved, axes = axes_from_templates(templates)
        assert "empty" not in resolved
        assert set(resolved) == {"snapshot", "median", "corr"}
        assert "template 'empty'" in capsys.readouterr().err

    def test_no_template_with_files_is_an_error(self, tmp_path):
        with pytest.raises(ValueError, match="template 'a'"):
            axes_from_templates({"a": (tmp_path / "a" / "{x}.png").as_posix(),
                                 "b": (tmp_path / "b" / "{x}.png").as_posix()})

    def test_a_template_without_placeholders_is_one_fixed_image(self, templates, plot_tree):
        """A legend or overview belongs to every coordinate, so it has no axis."""
        templates["legend"] = (plot_tree / "median" / "L.png").as_posix()
        resolved, axes = axes_from_templates(templates)
        assert "legend" in resolved
        assert set(axes) == {"date", "pol", "band", "metric"}

    def test_a_missing_fixed_image_is_an_error(self, templates, tmp_path):
        templates["legend"] = (tmp_path / "legend.png").as_posix()
        with pytest.raises(ValueError, match="does not exist"):
            axes_from_templates(templates)


# ---------------------------------------------------------------------------
# Resolution: inert axes
# ---------------------------------------------------------------------------

class TestPathResolution:
    def test_an_axis_outside_the_template_does_not_change_the_path(self, multi_config):
        coord = {"template": "median", "band": "L", "date": DATES[0], "pol": "H",
                 "metric": "pearson"}
        first = multi_config.path_for(coord)
        assert first == multi_config.path_for({**coord, "date": DATES[1], "pol": "V"})
        assert first.endswith("median/L.png")

    def test_an_axis_of_the_template_does(self, multi_config):
        coord = {"template": "snapshot", "band": "L", "date": DATES[0], "pol": "H",
                 "metric": "pearson"}
        assert multi_config.path_for(coord) != multi_config.path_for({**coord, "pol": "V"})

    def test_inert_axes_are_the_ones_the_template_lacks(self, multi_config):
        assert multi_config.inert_axes({"template": "median"}) == {"date", "pol", "metric"}
        assert multi_config.inert_axes({"template": "snapshot"}) == {"metric"}
        assert multi_config.inert_axes({"template": "corr"}) == {"date", "pol"}

    def test_a_single_template_has_no_inert_axes(self, flat_config):
        assert flat_config.inert_axes({"sensor": "A", "date": "d1"}) == set()

    def test_a_shared_file_is_read_once(self, multi_config):
        """2 dates x 2 pols x 2 metrics of 'median' name the same file."""
        jobs, keys_of_path = coord_jobs(multi_config, multi_config.axes)
        n_coords = 3 * len(DATES) * len(POLS) * len(BANDS) * len(METRICS)
        assert sum(len(k) for k in keys_of_path.values()) == n_coords
        # snapshot 2*2*2, median 2, corr 2*2
        assert len(jobs) == 8 + 2 + 4

    def test_every_coordinate_gets_a_pixmap(self, multi_config, qtbot):
        from juxt.loader import preload

        pixmaps = preload(multi_config, multi_config.axes)
        n_coords = 3 * len(DATES) * len(POLS) * len(BANDS) * len(METRICS)
        assert len(pixmaps) == n_coords
        assert not any(pm.isNull() for pm in pixmaps.values())


# ---------------------------------------------------------------------------
# Config validation and YAML round-trip
# ---------------------------------------------------------------------------

class TestConfigValidation:
    def test_templates_need_the_axis_that_selects_them(self):
        with pytest.raises(ValueError, match="template_axis"):
            Config(template="a/{x}.png", axes={"x": ["1"]}, keys={},
                   templates={"a": "a/{x}.png", "b": "b/{x}.png"})

    def test_the_template_axis_must_be_an_axis(self):
        with pytest.raises(ValueError, match="not one of the axes"):
            Config(template="a/{x}.png", axes={"x": ["1"]}, keys={},
                   templates={"a": "a/{x}.png", "b": "b/{x}.png"},
                   template_axis="template")

    def test_every_label_needs_a_template(self):
        with pytest.raises(ValueError, match="no template for template value"):
            Config(template="a/{x}.png", axes={"template": ["a", "b", "c"], "x": ["1"]},
                   keys={}, templates={"a": "a/{x}.png", "b": "b/{x}.png"},
                   template_axis="template")


class TestYamlRoundTrip:
    def test_dump_and_load_keep_the_templates(self, multi_config, tmp_path):
        path = tmp_path / "cfg.yaml"
        dump_config(multi_config, str(path))
        back = load_config(str(path))
        assert back.templates == multi_config.templates
        assert back.template_axis == "template"
        assert list(back.axes) == list(multi_config.axes)   # selector axis stays first

    def test_a_list_of_templates_is_labelled(self, templates, tmp_path):
        path = tmp_path / "cfg.yaml"
        path.write_text(
            "templates:\n"
            + "".join(f"  - {t}\n" for t in templates.values())
            + "axes:\n  band: [L, X]\n"
        )
        cfg = load_config(str(path))
        assert list(cfg.templates) == ["snapshot", "median", "corr"]
        assert cfg.axes["template"] == ["snapshot", "median", "corr"]

    def test_template_and_templates_together_are_rejected(self, tmp_path):
        path = tmp_path / "cfg.yaml"
        path.write_text("template: a/{x}.png\ntemplates:\n  a: a/{x}.png\n"
                        "  b: b/{x}.png\naxes:\n  x: [1]\n")
        with pytest.raises(ValueError, match="both 'template' and 'templates'"):
            load_config(str(path))

    def test_one_template_in_templates_is_rejected(self, tmp_path):
        path = tmp_path / "cfg.yaml"
        path.write_text("templates:\n  a: a/{x}.png\naxes:\n  x: [1]\n")
        with pytest.raises(ValueError, match="at least two templates"):
            load_config(str(path))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _args(paths, **kw):
    base = dict(path=paths[0], paths=list(paths), cached=False, full_path=False,
                template_axis=None, separator=None, auto=True, max_depth=None,
                list_axes=True)
    base.update(kw)
    return argparse.Namespace(**base)


class TestCli:
    def test_several_paths_become_one_session(self, templates):
        from juxt.__main__ import _resolve_config

        cfg = _resolve_config(_args(list(templates.values())), {}, None, rename=False)
        assert cfg.template_axis == "template"
        assert list(cfg.axes) == ["template", "date", "pol", "band", "metric"]

    def test_the_selector_axis_can_be_renamed(self, templates):
        from juxt.__main__ import _resolve_config

        cfg = _resolve_config(_args(list(templates.values()), template_axis="group"),
                              {}, None, rename=False)
        assert cfg.template_axis == "group"
        assert "group" in cfg.axes

    def test_a_name_clash_with_a_placeholder_is_reported(self, templates):
        from juxt.__main__ import _resolve_config

        with pytest.raises(ValueError, match="already a placeholder"):
            _resolve_config(_args(list(templates.values()), template_axis="band"),
                            {}, None, rename=False)

    def test_the_same_template_twice_is_rejected(self, templates):
        from juxt.__main__ import _resolve_config

        paths = list(templates.values())
        with pytest.raises(ValueError, match="more than once"):
            _resolve_config(_args([paths[0], paths[0]]), {}, None, rename=False)

    def test_a_directory_among_the_paths_is_rejected(self, templates, plot_tree):
        from juxt.__main__ import _resolve_config

        paths = [list(templates.values())[0], str(plot_tree)]
        with pytest.raises(ValueError, match="all be .*templates"):
            _resolve_config(_args(paths), {}, None, rename=False)

    def test_the_selector_axis_can_be_pinned_to_pick_the_templates(self, templates):
        """`--template median corr` opens only those PATHs, in that order."""
        from juxt.__main__ import _resolve_config
        from juxt.detect import parse_pins

        cfg = _resolve_config(_args(list(templates.values())),
                              parse_pins({"template": ["median", "corr"]}), None, rename=False)
        assert cfg.axes["template"] == ["median", "corr"]
        assert set(cfg.templates) == {"median", "corr"}
        assert "pol" not in cfg.axes      # only 'snapshot' had it

    def test_a_pattern_pins_the_selector_axis_too(self, templates):
        from juxt.__main__ import _resolve_config
        from juxt.detect import parse_pins

        cfg = _resolve_config(_args(list(templates.values())),
                              parse_pins({"template": ["*r*"]}), None, rename=False)
        assert list(cfg.templates) == ["corr"]

    def test_a_selector_pin_matching_nothing_is_reported(self, templates):
        from juxt.__main__ import _resolve_config
        from juxt.detect import parse_pins

        with pytest.raises(ValueError, match="matches none of"):
            _resolve_config(_args(list(templates.values())),
                            parse_pins({"template": ["nope"]}), None, rename=False)

    def test_a_pin_that_empties_one_template_drops_only_that_one(self, templates, plot_tree,
                                                                 capsys):
        """A pin on a shared axis that one plot type has no file for."""
        from juxt.__main__ import _resolve_config
        from juxt.detect import parse_pins

        for metric in METRICS:                       # corr has band X only, now
            (plot_tree / "corr" / metric / "L.png").unlink()
        cfg = _resolve_config(_args(list(templates.values())),
                              parse_pins({"band": ["L"]}), None, rename=False)
        assert set(cfg.templates) == {"snapshot", "median"}
        assert "template 'corr'" in capsys.readouterr().err
        assert "metric" not in cfg.axes

    def test_all_templates_empty_is_an_error(self, templates):
        from juxt.__main__ import _resolve_config
        from juxt.detect import parse_pins

        with pytest.raises(ValueError, match="matches no files"):
            _resolve_config(_args(list(templates.values())),
                            parse_pins({"band": ["Q*"]}), None, rename=False)

    def test_list_axes_says_which_templates_an_axis_belongs_to(self, templates, capsys):
        from juxt.__main__ import _list_axes

        assert _list_axes(_args(list(templates.values())), {}) == 0
        out = capsys.readouterr().out
        assert "templates:" in out
        assert "template (3):" in out
        assert "(only: snapshot)" in out            # pol
        assert "(only: corr)" in out                # metric
        assert "band (2):      L  X\n" in out       # every template has it: no note

    def test_parse_args_collects_several_paths(self, monkeypatch):
        from juxt.__main__ import _parse_args

        monkeypatch.setattr("sys.argv", ["juxt", "a/{x}.png", "b/{y}.png", "--x", "1"])
        args, pins = _parse_args()
        assert args.paths == ["a/{x}.png", "b/{y}.png"]
        assert args.path == "a/{x}.png"             # the rest of juxt uses the first
        assert pins == {"x": ["1"]}


# ---------------------------------------------------------------------------
# Viewer
# ---------------------------------------------------------------------------

class TestViewer:
    @pytest.fixture
    def view(self, multi_config, qtbot):
        from juxt.loader import preload
        from juxt.viewer import ImageView

        v = ImageView(multi_config, preload(multi_config, multi_config.axes))
        qtbot.addWidget(v)
        v.resize(400, 300)
        v.show()
        return v

    def _set(self, view, **coord):
        for name, value in coord.items():
            i = view.axis_names.index(name)
            view.pos[i] = view.axis_values[i].index(value)

    def test_inert_axes_follow_the_current_template(self, view):
        self._set(view, template="median")
        assert {view.axis_names[i] for i in view.inert_axes()} == {"date", "pol", "metric"}
        self._set(view, template="snapshot")
        assert {view.axis_names[i] for i in view.inert_axes()} == {"metric"}

    def test_navigating_an_inert_axis_keeps_the_image(self, view):
        self._set(view, template="median", band="L")
        before = view._key_to_path(view._key())
        self._set(view, date=DATES[1])
        assert view._key_to_path(view._key()) == before

    def test_the_path_of_the_current_image_comes_from_its_own_template(self, view):
        self._set(view, template="corr", band="X", metric="spearman")
        assert view._key_to_path(view._key()).endswith("corr/spearman/X.png")

    def test_the_status_bar_dims_the_inert_axes(self, multi_config, qtbot):
        from juxt.loader import preload
        from juxt.viewer import MainWindow

        w = MainWindow(multi_config, preload(multi_config, multi_config.axes), watch=False)
        qtbot.addWidget(w)
        w.resize(1400, 700)
        w.show()
        v = w.view
        i = v.axis_names.index("template")
        v.pos[i] = v.axis_values[i].index("median")
        v._flash_msg = None
        w._update_status()
        html = w._status_label._full_html
        assert html is not None
        dimmed = {part.split("=")[0] for part in
                  __import__("re").findall(r'color:[^"]+">([^<]*)', html)}
        assert dimmed == {"date", "pol", "metric"}

    def test_the_active_value_of_an_inert_axis_is_dimmed_too(self, multi_config, qtbot):
        """Highlighting the value you are on would promise a move that does nothing."""
        import re

        from juxt import theme
        from juxt.loader import preload
        from juxt.viewer import MainWindow

        w = MainWindow(multi_config, preload(multi_config, multi_config.axes), watch=False)
        qtbot.addWidget(w)
        w.resize(1400, 700)
        w.show()
        v = w.view
        i = v.axis_names.index("template")
        v.pos[i] = v.axis_values[i].index("median")
        v._active_axis = v.axis_names.index("date")      # date was the last axis moved
        v._flash_msg = None
        w._update_status()
        html = w._status_label._full_html
        part = next(p for p in re.findall(r'<span style="[^"]*">[^<]*</span>', html)
                    if "date=" in p)
        assert f"color:{theme.current().dim}" in part
        assert theme.current().accent not in part

    def test_the_sidebar_dims_an_inert_axis(self, multi_config, qtbot):
        from juxt.loader import preload
        from juxt.viewer import MainWindow

        w = MainWindow(multi_config, preload(multi_config, multi_config.axes), watch=False,
                       show_info=True)
        qtbot.addWidget(w)
        w.resize(1400, 700)
        w.show()
        v = w.view
        i = v.axis_names.index("template")
        v.pos[i] = v.axis_values[i].index("median")
        html = w._info_panel._axes_html(v, 300)
        from juxt import theme

        assert f"color:{theme.current().dim}" in html
        # including the value it currently sits on, which is no more navigable
        current = v.axis_values[v.axis_names.index("date")][0]
        segment = next(seg for seg in html.split("<br>") if current in seg)
        assert f"color:{theme.current().dim}" in segment

    def test_a_changed_file_updates_every_coordinate_showing_it(self, view, plot_tree):
        """The watcher sees one file; with inert axes it stands at many keys."""
        path = (plot_tree / "median" / "L.png").as_posix()
        self._set(view, template="median", band="L", date=DATES[0], pol="H")
        before = view.pixmaps[tuple(view.pos)].cacheKey()
        (plot_tree / "median" / "L.png").write_bytes(make_png(255, 0, 0))
        view._path_to_key = view._build_path_to_key()
        view._on_file_changed(path)
        keys = view._path_to_key[path]
        assert len(keys) == len(DATES) * len(POLS) * len(METRICS)
        assert {view.pixmaps[k].cacheKey() for k in keys} == {view.pixmaps[keys[0]].cacheKey()}
        assert view.pixmaps[tuple(view.pos)].cacheKey() != before

    def test_an_inert_axis_is_marked_by_its_name_and_never_struck(self, multi_config, qtbot):
        """Inertness belongs to the whole axis, so it is said once, in the
        header; the strikethrough stays reserved for a value with no file."""
        from juxt import theme
        from juxt.loader import preload
        from juxt.viewer import MainWindow

        w = MainWindow(multi_config, preload(multi_config, multi_config.axes), watch=False,
                       show_info=True, dim_missing=True, missing_style="strikethrough")
        qtbot.addWidget(w)
        w.resize(1400, 700)
        w.show()
        v = w.view
        i = v.axis_names.index("template")
        v.pos[i] = v.axis_values[i].index("median")
        html = w._info_panel._axes_html(v, 420)
        t = theme.current()
        inert_names = {v.axis_names[j] for j in v.inert_axes()}
        for name in inert_names:
            head = next(seg for seg in html.split("<a href=") if f">{name}</span>" in seg
                        or f"&nbsp;{name}</span>" in seg)
            assert f"color:{t.header_dim}" in head
        # 'band' applies here, so its header keeps the normal colour
        assert f"color:{t.header}'" in html
        date = v.axis_values[v.axis_names.index("date")][1]
        segment = next(seg for seg in html.split("<br>") if date in seg)
        assert "line-through" not in segment

    def test_the_command_line_reopens_every_template(self, view):
        cmd = view.cli_command()
        for template in view.config.templates.values():
            assert template in cmd
        assert "--template " not in cmd    # the selector axis is not a placeholder
