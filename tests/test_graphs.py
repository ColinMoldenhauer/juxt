"""Pixel -> data calibration of graphs read off a static plot (no Qt)."""
import math

import pytest

from juxt import graph_time

from juxt.graphs import (Graph, GraphAxis, GraphSet, GraphStore, apply_range,
                         fmt_value)


def _graph(**kw):
    # Image y runs downwards: (0, 0) is the bottom-left corner of the plot.
    return Graph("G1", (100, 400), (500, 100), **kw)


class TestAxis:
    def test_linear(self):
        a = GraphAxis(10, 30)
        assert a.to_data(0.5) == 20
        assert a.to_graph(30) == 1

    def test_log_is_linear_in_the_exponent(self):
        a = GraphAxis(1e-3, 10, log=True)
        assert a.to_data(0) == pytest.approx(1e-3)
        assert a.to_data(0.75) == pytest.approx(1.0)
        assert a.to_graph(1.0) == pytest.approx(0.75)

    @pytest.mark.parametrize("axis", [GraphAxis(1, 1), GraphAxis(0, 10, log=True),
                                      GraphAxis(-1, 10, log=True)])
    def test_invalid_axes_are_refused(self, axis):
        with pytest.raises(ValueError):
            axis.validate()


class TestGraph:
    def test_corners_are_zero_and_one_whatever_their_direction(self):
        g = _graph()
        assert g.frac(100, 400) == (0, 0)
        assert g.frac(500, 100) == (1, 1)
        assert g.frac(300, 250) == (0.5, 0.5)    # image y runs the other way

    def test_uncalibrated_data_is_the_graph_coordinate(self):
        g = _graph()
        assert g.data(200, 250) == (0.25, 0.5)
        assert not g.calibrated

    def test_calibrated_roundtrip_with_a_log_y(self):
        g = _graph(x=GraphAxis(0, 100), y=GraphAxis(1e-2, 1e2, log=True))
        vx, vy = g.data(300, 250)
        assert (vx, vy) == pytest.approx((50, 1.0))
        assert g.pixel(vx, vy) == pytest.approx((300, 250))
        assert g.calibrated

    def test_degenerate_corners_are_refused(self):
        with pytest.raises(ValueError):
            Graph("G", (10, 10), (10, 50))

    def test_contains_and_rect(self):
        g = _graph()
        assert g.contains(300, 250) and not g.contains(50, 250)
        assert g.rect() == (100, 100, 500, 400)


class TestApplyRange:
    def test_four_numbers_and_flags(self):
        g = _graph()
        apply_range(g, ["0", "100", "1e-3", "10", "ylog"])
        assert (g.x, g.y) == (GraphAxis(0, 100), GraphAxis(1e-3, 10, True))

    def test_flags_alone_keep_the_ends(self):
        g = _graph(x=GraphAxis(1, 100), y=GraphAxis(0, 5))
        apply_range(g, ["xlog"])
        assert (g.x, g.y) == (GraphAxis(1, 100, True), GraphAxis(0, 5))
        apply_range(g, ["lin"])
        assert not g.x.log

    @pytest.mark.parametrize("tokens", [["1", "2", "3"], ["a", "b", "c", "d"],
                                        ["0", "10", "0", "10", "xlog"], ["1", "1", "0", "1"]])
    def test_bad_input_changes_nothing(self, tokens):
        g = _graph(x=GraphAxis(2, 3))
        with pytest.raises(ValueError):
            apply_range(g, tokens)
        assert g.x == GraphAxis(2, 3) and g.y == GraphAxis()


class TestGraphSet:
    def test_names_are_reused_after_removal_and_the_new_graph_is_selected(self):
        s = GraphSet()
        a, b = s.add((0, 0), (1, 1)), s.add((2, 2), (3, 3))
        assert (a.name, b.name, s.current()) == ("G1", "G2", b)
        s.remove(a)
        assert s.current() is b and s.add((0, 0), (5, 5)).name == "G1"

    def test_hit_prefers_the_selected_of_overlapping_graphs(self):
        s = GraphSet()
        a, b = s.add((0, 0), (100, 100)), s.add((50, 50), (150, 150))
        assert s.hit(75, 75) is b
        s.select(a)
        assert s.hit(75, 75) is a and s.hit(120, 120) is b and s.hit(200, 200) is None

    def test_find_by_name_or_number(self):
        s = GraphSet()
        a = s.add((0, 0), (1, 1))
        assert s.find("g1") is a and s.find("1") is a and s.find("2") is None


class TestGraphStore:
    def test_shared_is_one_set_per_template_label(self):
        st = GraphStore()
        st.get("L1", (0, 1), create=True).add((0, 0), (1, 1))
        assert st.get("L1", (5, 5)) is st.get("L1", (0, 1))
        assert st.get("L2", (0, 1)) is None

    def test_unshared_is_one_set_per_image(self):
        st = GraphStore(shared=False)
        st.get("L1", (0, 1), create=True).add((0, 0), (1, 1))
        assert st.get("L1", (0, 2)) is None

    def test_switching_scope_keeps_the_graphs_of_the_image_on_show(self):
        st = GraphStore()
        st.get("L", (0,), create=True).add((0, 0), (1, 1))
        st.set_shared(False, "L", (0,))
        assert st.get("L", (0,)) and st.get("L", (1,)) is None
        st.get("L", (0,)).add((5, 5), (6, 6))
        st.set_shared(True, "L", (0,))      # the shared set already exists: it wins
        assert len(st.get("L", (0,)).graphs) == 1


def test_fmt_value():
    assert fmt_value(0) == "0" and fmt_value(1234.5678) == "1235"
    assert fmt_value(1 / 3) == "0.3333" and fmt_value(1.5e-6) == "1.5e-06"
    assert not math.isnan(float(fmt_value(2.0)))


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

from juxt.graphs import (is_range_token, pattern_id, read_file, store_from_dict,
                         store_to_dict, write_file)


def _store(shared=True):
    st = GraphStore(shared)
    gs = st.get("L1", (0, 1), create=True)
    g = gs.add((10, 90), (90, 10))
    g.x, g.y = GraphAxis(0, 100), GraphAxis(1e-3, 10, True)
    gs.add((20, 80), (40, 60))
    gs.selected = 0
    return st


def _coord(key):
    return {"a": str(key[0]), "b": str(key[1])}


def _key(coord):
    try:
        return (int(coord["a"]), int(coord["b"]))
    except (KeyError, TypeError):
        return None


class TestPersistence:
    def test_shared_round_trip_keeps_calibration_selection_and_order(self):
        data = store_to_dict(_store(), _coord, "pat")
        st, skipped = store_from_dict(data, _key, {"L1"})
        gs = st.get("L1", (9, 9))
        assert skipped == 0 and st.shared
        assert [g.name for g in gs.graphs] == ["G1", "G2"] and gs.selected == 0
        assert gs.graphs[0].y == GraphAxis(1e-3, 10, True) and gs.graphs[0].p1 == (90, 10)

    def test_unshared_sets_are_named_by_axis_values_not_indices(self):
        st = _store(shared=False)
        data = store_to_dict(st, _coord)
        assert data["shared"] is False and data["sets"][0]["coord"] == {"a": "0", "b": "1"}
        back, _ = store_from_dict(data, _key, {"L1"})
        assert back.get("L1", (0, 1)) and back.get("L1", (0, 0)) is None

    def test_sets_that_no_longer_fit_are_counted_not_loaded(self):
        data = store_to_dict(_store(shared=False), _coord)
        st, skipped = store_from_dict(data, lambda c: None, {"L1"})        # image is gone
        assert skipped == 1 and not list(st.items())
        st, skipped = store_from_dict(data, _key, {"other"})               # template is gone
        assert skipped == 1 and not list(st.items())

    @pytest.mark.parametrize("data", [None, [], {"version": 99, "sets": []},
                                      {"version": 1, "sets": [{"label": "", "graphs": [{"name": "G"}]}]},
                                      {"version": 1, "sets": [{"label": "", "graphs": [
                                          {"name": "G", "p0": [0, 0], "p1": [0, 5]}]}]},
                                      {"version": 1, "sets": [{"label": "", "graphs": [
                                          {"name": "G", "p0": [0, 0], "p1": [1, 5],
                                           "x": {"lo": -1, "hi": 5, "log": True}}]}]}])
    def test_malformed_files_are_a_value_error(self, data):
        with pytest.raises(ValueError):
            store_from_dict(data, _key, None)

    def test_file_round_trip_and_no_leftover_temp_file(self, tmp_path):
        path = tmp_path / "deep" / "g.yaml"
        write_file(path, store_to_dict(_store(), _coord, "pat"))
        assert [p.name for p in path.parent.iterdir()] == ["g.yaml"]
        st, _ = store_from_dict(read_file(path), _key, {"L1"})
        assert st.get("L1", (0, 0)).graphs[0].x == GraphAxis(0, 100)

    def test_invalid_yaml_is_a_value_error(self, tmp_path):
        (tmp_path / "bad.yaml").write_text("a: [unclosed")
        with pytest.raises(ValueError):
            read_file(tmp_path / "bad.yaml")

    def test_pattern_id_is_stable_and_tells_patterns_apart(self):
        assert pattern_id(["a/{x}.png"]) == pattern_id(["a/{x}.png"])
        assert pattern_id(["a/{x}.png"]) != pattern_id(["a/{x}.png", "@host"])


def test_find_by_index_can_be_switched_off():
    s = GraphSet()
    a = s.add((0, 0), (1, 1))
    assert s.find("1") is a and s.find("1", by_index=False) is None and s.find("G1", by_index=False) is a


@pytest.mark.parametrize("tok,expected", [("1e-3", True), ("-5", True), ("xlog", True), ("LOG", True),
                                          ("lin", True), ("G1", False), ("g", False)])
def test_is_range_token(tok, expected):
    assert is_range_token(tok) is expected


class TestReadoutText:
    def test_data_values_capitalised_with_graph_coordinates_after(self):
        g = _graph(x=GraphAxis(0, 100), y=GraphAxis(0, 5))
        px = g.p0[0] + 0.25 * (g.p1[0] - g.p0[0])
        py = g.p0[1] + 0.5 * (g.p1[1] - g.p0[1])
        assert g.readout_text(*g.data(px, py)) == "G1  X=25  Y=2.5  (x=0.250  y=0.500)"

    def test_uncalibrated_shows_graph_coordinates_only(self):
        g = _graph()
        text = g.readout_text(0.25, 0.5)
        assert text == "G1  x=0.250  y=0.500" and "X=" not in text

    def test_log_axis_graph_coordinate_is_linear_in_decades(self):
        g = _graph(x=GraphAxis(1, 100, log=True), y=GraphAxis(0, 2))
        assert g.readout_text(10, 1) == "G1  X=10  Y=1  (x=0.500  y=0.500)"

    def test_time_axis_shows_a_date(self):
        lo, hi = graph_time.parse_datetime("2020-01-01")[0], graph_time.parse_datetime("2021-01-01")[0]
        g = _graph(x=GraphAxis(lo, hi, time=True), y=GraphAxis(0, 1))
        text = g.readout_text((lo + hi) / 2, 0.5)
        assert "X=2020-07-" in text and "(x=0.500  y=0.500)" in text

    def test_value_text_for_the_copy_message(self):
        assert _graph(x=GraphAxis(0, 100), y=GraphAxis(0, 5)).value_text(25, 2.5) == "X=25  Y=2.5"
        assert _graph().value_text(0.25, 0.5) == "x=0.250  y=0.500"

    def test_an_axis_without_data_values_shows_a_dash(self):
        g = _graph(x=GraphAxis(0, 100))
        assert g.readout_text(50, 0.5) == "G1  X=50  Y=-  (x=0.500  y=0.500)"
        g = _graph(y=GraphAxis(100, 300))
        assert g.readout_text(0.25, 200) == "G1  X=-  Y=200  (x=0.250  y=0.500)"
        assert g.value_text(0.25, 200) == "X=-  Y=200"

    def test_copy_leaves_an_unset_axis_empty(self):
        assert _graph(x=GraphAxis(0, 100)).copy_text(50, 0.5) == "50\t"
        assert _graph(y=GraphAxis(100, 300)).copy_text(0.25, 200) == "\t200"
        assert _graph(x=GraphAxis(0, 100), y=GraphAxis(0, 5)).copy_text(50, 2.5) == "50\t2.5"
        assert _graph().copy_text(0.25, 0.5) == "0.25\t0.5"                  # no data values: the graph coordinates

    def test_is_set(self):
        assert not GraphAxis().is_set and GraphAxis(0, 2).is_set and GraphAxis(log=True).is_set

    def test_a_range_of_0_to_1_is_still_a_range_once_given(self):
        g = _graph(x=GraphAxis(0, 100), y=GraphAxis(0, 1, known=True))
        assert g.readout_text(50, 0.5) == "G1  X=50  Y=0.5  (x=0.500  y=0.500)"
        g = _graph(x=GraphAxis(0, 100))
        apply_range(g, ["0", "100", "0", "1"])                 # typed: known, though y is the default
        assert g.y.known and g.readout_text(50, 0.5) == "G1  X=50  Y=0.5  (x=0.500  y=0.500)"

    def test_known_survives_the_graph_file(self):
        g = _graph(x=GraphAxis(0, 100), y=GraphAxis(0, 1, known=True))
        back = Graph.from_dict(g.to_dict())
        assert back.y.known and back.x.is_set and not back.x.known      # x by its values, y by the flag
        assert "known" not in g.to_dict()["x"] and g.to_dict()["y"]["known"] is True
        assert not Graph.from_dict(_graph().to_dict()).calibrated
