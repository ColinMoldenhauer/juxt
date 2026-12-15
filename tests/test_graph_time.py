"""Dates on a graph axis: parsing labels, formatting readouts, the time axis."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from juxt import graph_time as gt
from juxt.graphs import (Graph, GraphAxis, GraphSet, GraphStore, apply_range, is_range_token, store_from_dict,
                         store_to_dict)


def sec(y, m=1, d=1, H=0, M=0, S=0):
    return datetime(y, m, d, H, M, S, tzinfo=timezone.utc).timestamp()


class TestParse:
    @pytest.mark.parametrize("text, want", [
        ("2020", [sec(2020)]),
        ("2020-03", [sec(2020, 3)]),
        ("2020/03", [sec(2020, 3)]),
        ("2020-03-15", [sec(2020, 3, 15)]),
        ("2020/03/15", [sec(2020, 3, 15)]),
        ("2020-03-15 12:30", [sec(2020, 3, 15, 12, 30)]),
        ("2020-03-15T12:30:45", [sec(2020, 3, 15, 12, 30, 45)]),
        ("15.03.2020", [sec(2020, 3, 15)]),
        ("Jan 2020", [sec(2020)]),
        ("jan-2020", [sec(2020)]),
        ("March 2021", [sec(2021, 3)]),
        ("15 Mar 2020", [sec(2020, 3, 15)]),
        ("Sept 2020", [sec(2020, 9)]),
    ])
    def test_formats(self, text, want):
        assert gt.parse_datetime(text) == want

    def test_slash_dates_may_mean_either_order(self):
        assert gt.parse_datetime("03/04/2020") == [sec(2020, 4, 3), sec(2020, 3, 4)]       # day first, month first

    def test_slash_dates_with_one_reading(self):
        assert gt.parse_datetime("15/03/2020") == [sec(2020, 3, 15)]
        assert gt.parse_datetime("03/15/2020") == [sec(2020, 3, 15)]

    @pytest.mark.parametrize("text", ["", "hello", "12.5", "20", "1234567", "2020-13", "2020-02-30", "Foo 2020",
                                      "99999", "1000", "3000", "10:30", "Date"])
    def test_not_dates(self, text):
        assert gt.parse_datetime(text) == []

    def test_years(self):
        assert gt.is_year("2014") and gt.is_year(" 1999 ")
        assert not gt.is_year("1000") and not gt.is_year("20144") and not gt.is_year("2014-01")

    def test_date_tokens_need_more_than_digits(self):
        assert gt.is_date_token("2020-03-01") and gt.is_date_token("Jan 2020")
        assert not gt.is_date_token("2020") and not gt.is_date_token("12.5")


class TestFormat:
    def test_the_readout_gets_more_digits_on_shorter_axes(self):
        s = sec(2020, 3, 15, 12, 30, 45)
        assert gt.fmt_time(s, 10 * 365 * 86400) == "2020-03-15"
        assert gt.fmt_time(s, 2 * 86400) == "2020-03-15 12:30"
        assert gt.fmt_time(s, 3600) == "2020-03-15 12:30:45"

    def test_iso_round_trips(self):
        for s in (sec(2020), sec(2020, 3, 15), sec(2020, 3, 15, 12, 30, 45)):
            assert gt.parse_datetime(gt.iso(s)) == [s]

    def test_midnight_is_a_plain_date(self):
        assert gt.iso(sec(2020, 3, 15)) == "2020-03-15"

    def test_out_of_range_falls_back_to_the_number(self):
        assert gt.fmt_time(1e30, 1.0) == "1e+30" and gt.iso(1e30) == "1e+30"


class TestAxis:
    def test_a_time_axis_is_linear_in_seconds(self):
        a = GraphAxis(sec(2020), sec(2021), time=True)
        assert a.to_data(0.5) == pytest.approx((sec(2020) + sec(2021)) / 2)
        assert a.to_graph(sec(2020, 7, 1)) == pytest.approx(182 / 366, abs=0.01)

    def test_readout_text(self):
        a = GraphAxis(sec(2014), sec(2024), time=True)
        assert a.fmt(sec(2019, 3, 14)) == "2019-03-14"
        assert a.copy_text(sec(2019, 3, 14, 6)) == "2019-03-14T06:00:00"
        n = GraphAxis(0, 10)
        assert n.fmt(3.14159) == "3.142" and n.copy_text(3.14159) == "3.14159"

    def test_edit_text_reads_back(self):
        a = GraphAxis(sec(2014), sec(2024, 6, 1), time=True)
        assert [gt.parse_datetime(a.edit_text(v)) for v in (a.lo, a.hi)] == [[a.lo], [a.hi]]

    def test_time_and_log_exclude_each_other(self):
        with pytest.raises(ValueError, match="time axis"):
            GraphAxis(1.0, 2.0, log=True, time=True).validate()

    def test_the_time_flag_survives_the_yaml_round_trip(self):
        store = GraphStore(True)
        gs = store.get("T", (0, 0), create=True)
        g = gs.add((10, 90), (110, 10))
        g.x = GraphAxis(sec(2014), sec(2024), time=True)
        g.y = GraphAxis(0.0, 5.0)
        data = store_to_dict(store, lambda k: {"a": str(k[0])})
        saved = data["sets"][0]["graphs"][0]
        assert saved["x"]["time"] is True and "time" not in saved["y"]
        again, skipped = store_from_dict(data, lambda c: None, {"T"})
        g2 = again.get("T", (0, 0)).graphs[0]
        assert g2.x.time and not g2.y.time and g2.x.lo == g.x.lo


class TestApplyRange:
    @staticmethod
    def graph():
        return Graph("G1", (0, 100), (100, 0))

    def test_dates_make_a_time_axis(self):
        g = self.graph()
        apply_range(g, ["2020-01-01", "2021-01-01", "0", "5"])
        assert g.x.time and g.x.lo == sec(2020) and g.x.hi == sec(2021)
        assert not g.y.time and (g.y.lo, g.y.hi) == (0.0, 5.0)

    def test_month_names(self):
        g = self.graph()
        apply_range(g, ["Jan 2020", "Jan 2021", "0", "5"])
        assert g.x.time and g.x.hi == sec(2021)

    def test_the_flag_makes_bare_years_dates(self):
        g = self.graph()
        apply_range(g, ["2014", "2024", "0", "5", "xtime"])
        assert g.x.time and g.x.lo == sec(2014)
        h = self.graph()
        apply_range(h, ["2014", "2024", "0", "5"])
        assert not h.x.time and h.x.lo == 2014.0

    def test_y_can_be_the_time_axis(self):
        g = self.graph()
        apply_range(g, ["0", "10", "2020-01-01", "2020-06-01"])
        assert g.y.time and not g.x.time

    def test_numbers_after_dates_make_it_numeric_again(self):
        g = self.graph()
        apply_range(g, ["2020-01-01", "2021-01-01", "0", "5"])
        apply_range(g, ["0", "10", "0", "5"])
        assert not g.x.time

    def test_a_time_axis_stays_when_only_a_scale_changes(self):
        g = self.graph()
        apply_range(g, ["2020-01-01", "2021-01-01", "1", "5"])
        apply_range(g, ["ylog"])
        assert g.x.time and g.y.log

    def test_a_bad_date_changes_nothing(self):
        g = self.graph()
        apply_range(g, ["0", "10", "0", "5"])
        with pytest.raises(ValueError):
            apply_range(g, ["2020-01-01", "2020-13-45", "0", "5"])
        assert (g.x.lo, g.x.hi, g.x.time) == (0.0, 10.0, False)

    def test_one_date_and_one_number_is_an_error_not_a_guess(self):
        g = self.graph()
        with pytest.raises(ValueError):
            apply_range(g, ["2020-01-01", "5", "0", "1"])
        assert not g.x.time

    def test_dates_are_range_tokens_not_graph_names(self):
        assert is_range_token("2020-01-01") and is_range_token("xtime") and not is_range_token("G1")
