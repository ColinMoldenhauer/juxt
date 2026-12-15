"""Reading axis ranges from tick labels: parsing, fitting and the tesseract plumbing.

Nothing here needs tesseract itself.  A stand-in program on PATH replays a
recorded answer, so lookup, process handling and failure reporting are
exercised on every platform.
"""
from __future__ import annotations

import math
import os
import sys

import pytest

from juxt import graph_ocr
from juxt.graph_ocr import (Frame, OcrError, Word, date_labels, fit_axis, find_tesseract, ocr_words,
                            parse_number, parse_tsv, rotated_size, trim_bottom_ticks, trim_left_ticks)
from juxt.graph_ocr import _choose, _fits, _tick_variants

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def tsv_word(text, left, top, w, h, conf=96, level=5):
    return f"{level}\t1\t1\t1\t1\t1\t{left}\t{top}\t{w}\t{h}\t{conf}\t{text}"


def fake_tesseract(directory, tsv="", code=0):
    """A program named `tesseract` in *directory* that prints *tsv* and exits with *code*."""
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "out.tsv").write_text(tsv)
    if sys.platform == "win32":
        exe = directory / "tesseract.bat"
        exe.write_text(f'@echo off\r\ntype "%~dp0out.tsv"\r\nexit /b {code}\r\n')
    else:
        exe = directory / "tesseract"
        # shell builtins only: PATH holds nothing but this folder in the tests
        exe.write_text('#!/bin/sh\nwhile IFS= read -r line || [ -n "$line" ]; do printf \'%s\\n\' "$line"; '
                       f'done < "${{0%/*}}/out.tsv"\nexit {code}\n')
        exe.chmod(0o755)
    return exe


class TestParseNumber:
    @pytest.mark.parametrize("text, value", [
        ("20", 20.0), ("-5", -5.0), ("+3", 3.0), ("0.25", 0.25), (".5", 0.5), ("1e-3", 1e-3),
        ("2.5E4", 2.5e4), ("−3", -3.0), (" 7 ", 7.0),
        ("300-", 300.0),                      # the tick mark beside a y label reads as a trailing dash
        ("20.", 20.0),
    ])
    def test_numbers(self, text, value):
        assert parse_number(text) == pytest.approx(value)

    @pytest.mark.parametrize("text", ["", "-", "e", "Date", "1-0", "1.2.3", "--5", "nan", "inf", "1e"])
    def test_not_numbers(self, text):
        assert parse_number(text) is None


class TestParseTsv:
    def test_words_are_positioned_in_the_png(self):
        tsv = "\n".join([HEADER, tsv_word("20", 42, 72, 30, 36)])
        (w,) = parse_tsv(tsv)
        assert w.text == "20" and w.conf == 96
        assert (w.px, w.py, w.w, w.h) == (57, 90, 30, 36)

    def test_only_words_with_text_are_kept(self):
        tsv = "\n".join([HEADER, tsv_word("", 1, 1, 1, 1), tsv_word("block", 1, 1, 1, 1, level=2),
                         "garbage", tsv_word("5", 20, 20, 10, 10)])
        assert [w.text for w in parse_tsv(tsv)] == ["5"]


class TestFrame:
    """Pixels of the enlarged, padded, turned PNG map back to the image."""

    pad = graph_ocr.PAD

    def test_upright(self):
        f = Frame(100, 50, 40, 20, 3)
        # the strip's top left pixel sits at (pad, pad) in the PNG
        assert f.to_image(self.pad, self.pad) == pytest.approx((100, 50))
        assert f.to_image(self.pad + 30, self.pad + 60) == pytest.approx((110, 70))

    @pytest.mark.parametrize("angle", [90, -90, 45, -45, 30])
    def test_turning_and_mapping_back_agree(self, angle):
        """Turn a point the way the viewer turns the strip, then map it back."""
        f = Frame(100, 50, 40, 20, 3, angle)
        pw, ph = f.padded()
        w2, h2 = f.png_size()
        a = math.radians(angle)
        for ix, iy in ((105, 52), (120, 60), (139, 69)):       # image points inside the strip
            sx, sy = (ix - 100) * 3 + self.pad, (iy - 50) * 3 + self.pad   # in the padded strip
            dx, dy = sx - pw / 2, sy - ph / 2
            tx = dx * math.cos(a) - dy * math.sin(a) + w2 / 2     # clockwise turn about the centre
            ty = dx * math.sin(a) + dy * math.cos(a) + h2 / 2
            assert f.to_image(tx, ty) == pytest.approx((ix, iy), abs=1e-6)

    def test_sizes_of_turned_images(self):
        assert rotated_size(200, 100, 0) == (200, 100)
        assert rotated_size(200, 100, 90) == (100, 200)
        assert rotated_size(200, 100, -90) == (100, 200)
        assert rotated_size(200, 100, 45) == (213, 213)


class TestDateLabels:
    def word(self, text, px, py=20, w=None, h=14):
        return Word(text, 90, px, py, w if w is not None else 8 * len(text), h)

    def moments(self, words):
        return [(w.text, m) for w, m in date_labels(words)]

    def test_single_words(self):
        got = self.moments([self.word("2020-01", 40), self.word("2020-02", 140)])
        assert [t for t, _ in got] == ["2020-01", "2020-02"] and all(len(m) == 1 for _, m in got)

    def test_a_month_and_a_year_are_one_label(self):
        # "Jan" and "2020" side by side, then the next label far away
        ws = [self.word("Jan", 40, w=24), self.word("2020", 70, w=32), self.word("Apr", 200, w=24), self.word("2020", 230, w=32)]
        assert [t for t, _ in self.moments(ws)] == ["Jan 2020", "Apr 2020"]

    def test_a_date_and_a_time_are_one_label(self):
        ws = [self.word("2020-01-15", 60, w=80), self.word("12:00", 125, w=40)]
        (text, m), = self.moments(ws)
        assert text == "2020-01-15 12:00" and len(m) == 1

    def test_labels_far_apart_stay_separate(self):
        ws = [self.word("2018", 40), self.word("2020", 140)]
        assert [t for t, _ in self.moments(ws)] == ["2018", "2020"]

    def test_words_that_are_no_dates_are_ignored(self):
        assert self.moments([self.word("Date", 40), self.word("hello", 90), self.word("12.5", 140)]) == []

    def test_low_confidence_words_are_ignored(self):
        w = self.word("2020", 40)
        w.conf = 10
        assert date_labels([w], min_conf=40) == []
        assert len(date_labels([w])) == 1                       # tesseract's confidence says little for dates


class TestFitAxis:
    @staticmethod
    def labels(values, a, b, log=False):
        """(pixel, value) for each value on an axis with pixel = a * model + b."""
        return [(a * (math.log10(v) if log else v) + b, v) for v in values]

    def test_linear(self):
        fit = fit_axis(self.labels([0, 2, 4, 6, 8, 10], 75.0, 110.0))
        assert not fit.log and fit.used == fit.total == 6
        assert fit.value_at(110) == pytest.approx(0, abs=1e-6)
        assert fit.value_at(860) == pytest.approx(10, abs=1e-6)

    def test_log(self):
        fit = fit_axis(self.labels([1, 10, 100, 1000], 146.0, 480.0, log=True))
        assert fit.log
        assert fit.value_at(480) == pytest.approx(1)
        assert fit.value_at(480 + 3 * 146.0) == pytest.approx(1000)

    def test_a_reversed_axis_like_a_y_axis(self):
        fit = fit_axis(self.labels([100, 150, 200, 250, 300], -0.9, 480.0))
        assert not fit.log and fit.slope < 0
        assert fit.value_at(480 - 0.9 * 100) == pytest.approx(100, abs=1e-6)

    def test_a_log_axis_with_irregular_labels(self):
        fit = fit_axis(self.labels([1, 2, 3, 5, 7, 10, 15, 20], -1207.0, 700.0, log=True))
        assert fit.log and fit.used == 8

    def test_misread_labels_are_dropped(self):
        pts = self.labels([0, 2, 4, 6, 8, 10], 75.0, 110.0)
        pts[2] = (pts[2][0], 41.0)                       # a "4" read as "41"
        pts.append((300.0, 3.0))                         # junk that parsed as a number
        fit = fit_axis(pts)
        assert not fit.log and fit.used == 5 and fit.total == 7
        assert fit.value_at(860) == pytest.approx(10, abs=1e-6)

    def test_pixel_noise_is_tolerated(self):
        noise = [0.8, -0.6, 0.5, -0.9, 0.4, 0.0]
        pts = [(p + n, v) for (p, v), n in zip(self.labels([0, 2, 4, 6, 8, 10], 75.0, 110.0), noise)]
        fit = fit_axis(pts)
        assert fit.used == 6 and fit.rms < 1.0
        assert fit.value_at(860) == pytest.approx(10, rel=0.01)

    def test_too_few_labels(self):
        assert fit_axis(self.labels([0, 10], 75.0, 110.0)) is None
        assert fit_axis([]) is None

    def test_nothing_agrees(self):
        pts = [(100.0, 5.0), (210.0, 1.0), (330.0, 9.0), (390.0, 2.0), (500.0, 7.0)]
        assert fit_axis(pts) is None

    def test_a_time_axis_is_linear_in_seconds(self):
        from juxt import graph_time as gt
        years = [2014, 2016, 2018, 2020, 2022]
        secs = [gt.parse_datetime(str(y))[0] for y in years]
        pts = [(110 + (s - secs[0]) / 86400 / 365.25 * 75.0, s) for s in secs]      # 75 px per year
        fit = fit_axis(pts, allow_log=False)
        assert fit is not None and not fit.log and fit.used == 5

    def test_allow_log_false_never_returns_log(self):
        fit = fit_axis(self.labels([1, 10, 100, 1000], 146.0, 480.0, log=True), allow_log=False)
        assert fit is None or not fit.log

    def test_zero_or_negative_values_rule_out_log(self):
        fit = fit_axis(self.labels([-10, -5, 0, 5, 10], 40.0, 300.0))
        assert not fit.log and fit.value_at(300) == pytest.approx(0, abs=1e-6)


class TestTesseractLookup:
    def test_found_on_path_and_not_found_without(self, tmp_path, monkeypatch):
        exe = fake_tesseract(tmp_path / "bin")
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))
        assert find_tesseract() is not None
        assert os.path.basename(find_tesseract()).lower() == exe.name.lower()   # Windows adds .BAT in its own case
        (tmp_path / "empty").mkdir()
        monkeypatch.setenv("PATH", str(tmp_path / "empty"))
        assert find_tesseract() is None


class TestOcrWords:
    def png(self):
        return b"not really a png: the stand-in never looks at it"

    def test_words_of_the_program_output(self, tmp_path, monkeypatch):
        tsv = "\n".join([HEADER, tsv_word("20", 42, 72, 30, 36)])
        fake_tesseract(tmp_path / "bin", tsv)
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))
        (w,) = ocr_words(find_tesseract(), self.png())
        assert w.text == "20" and (w.px, w.py) == (57, 90)

    def test_a_failing_program_is_reported(self, tmp_path, monkeypatch):
        fake_tesseract(tmp_path / "bin", code=3)
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))
        with pytest.raises(OcrError, match="failed"):
            ocr_words(find_tesseract(), self.png())

    def test_a_missing_program_is_reported(self, tmp_path):
        with pytest.raises(OcrError, match="could not run"):
            ocr_words(str(tmp_path / "no-such-tesseract"), self.png())


class TestTrimTicks:
    """The tick marks next to the labels are cut off the strip, so they do not stick to the digits."""

    W, H = 200, 120

    def image(self, ink):
        grey = bytearray([255]) * (self.W * self.H)
        for x0, y0, x1, y1 in ink:
            for y in range(y0, y1):
                for x in range(x0, x1):
                    grey[y * self.W + x] = 0
        return bytes(grey)

    def test_left_ticks_are_cut_at_the_gap_before_the_label(self):
        # ticks 8 px long at x 92..99, a 4 px gap, then a label block at x 60..87
        grey = self.image([(92, y, 100, y + 2) for y in (20, 60, 100)] + [(60, 56, 88, 66)])
        assert trim_left_ticks(grey, self.W, (0, 10, 100, 110), (10, 110)) == 91

    def test_left_strip_without_ticks_is_unchanged(self):
        grey = self.image([(60, 56, 88, 66)])
        assert trim_left_ticks(grey, self.W, (0, 10, 100, 110), (10, 110)) == 100

    def test_left_ink_that_never_ends_is_not_a_tick(self):
        grey = self.image([(30, y, 100, y + 2) for y in (20, 60, 100)])       # 70 px: a line, not a tick
        assert trim_left_ticks(grey, self.W, (0, 10, 100, 110), (10, 110)) == 100

    def test_bottom_ticks_are_cut_at_the_gap_before_the_label(self):
        # ticks 8 px long at y 20..27 (right below the axis line), a 4 px gap, then labels at y 32..44
        grey = self.image([(x, 20, x + 2, 28) for x in (30, 90, 150)] + [(26, 32, 36, 44)])
        assert trim_bottom_ticks(grey, self.W, (0, 20, 200, 80), (20, 180)) == 28

    def test_bottom_strip_without_ticks_is_unchanged(self):
        grey = self.image([(26, 34, 36, 46)])
        assert trim_bottom_ticks(grey, self.W, (0, 20, 200, 80), (20, 180)) == 20


class TestPairingWithTicks:
    """A rotated label sits off its tick; the labels pair with the ticks in order."""

    def test_the_paired_variant_comes_first(self):
        pts = [(80.0, 1.0), (140.0, 2.0), (200.0, 3.0)]            # read 20 px left of the ticks
        out = _tick_variants(pts, [100.0, 160.0, 220.0])
        assert out == [[(100.0, 1.0), (160.0, 2.0), (220.0, 3.0)], pts]

    def test_with_a_missing_label_the_nearest_run_of_ticks_is_taken(self):
        pts = [(100.0, 1.0), (160.0, 2.0), (220.0, 3.0)]
        out = _tick_variants(pts, [40.0, 100.0, 160.0, 220.0])        # an extra tick at the start
        assert out[0] == pts and len(out) == 2
        out = _tick_variants([(95.0, 2.0), (155.0, 3.0), (215.0, 4.0)], [40.0, 100.0, 160.0, 220.0])
        assert out[0] == [(100.0, 2.0), (160.0, 3.0), (220.0, 4.0)]

    def test_no_pairing_without_enough_ticks(self):
        pts = [(100.0, 1.0), (160.0, 2.0), (220.0, 3.0)]
        assert _tick_variants(pts, [100.0, 160.0]) == [pts]
        assert _tick_variants(pts, None) == [pts]

    def words(self, texts, xs, y=50):
        return [Word(t, 90, x, y, 20, 14) for t, x in zip(texts, xs)]

    def test_labels_centred_off_their_ticks_are_fixed_by_the_ticks(self):
        # labels are read 25 px left of their ticks and unevenly (long and short words)
        ticks = [100.0, 175.0, 250.0, 325.0, 400.0]
        centres = [100 - 31, 175 - 20, 250 - 28, 325 - 18, 400 - 25]
        frame = Frame(0, 0, 600, 40, 1)
        pad = graph_ocr.PAD
        words = self.words(["0", "2", "4", "6", "8"], [c + pad for c in centres])
        fits, n = _fits(words, frame, 0, ticks, "numeric", rotated=True)
        fit = _choose(fits, "numeric", 0)
        assert n == 5 and fit.used == 5 and fit.rms < 0.5
        assert fit.value_at(100) == pytest.approx(0, abs=1e-6) and fit.value_at(400) == pytest.approx(8, abs=1e-6)


class TestKinds:
    """Numbers or dates: bare years along x are a time axis unless numbers are asked for."""

    frame = Frame(0, 0, 600, 40, 1)
    pad = graph_ocr.PAD

    def years(self, texts, xs):
        return [Word(t, 90, x + self.pad, 50, 32, 14) for t, x in zip(texts, xs)]

    def test_years_along_x_are_time_by_default(self):
        words = self.years(["2014", "2016", "2018", "2020", "2022"], [100, 250, 400, 550, 700])
        fits, _ = _fits(words, self.frame, 0, None, "auto", False)
        fit = _choose(fits, "auto", 0)
        assert fit.time and fit.years and fit.used == 5

    def test_numeric_asks_for_numbers(self):
        words = self.years(["2014", "2016", "2018", "2020", "2022"], [100, 250, 400, 550, 700])
        fits, _ = _fits(words, self.frame, 0, None, "numeric", False)
        fit = _choose(fits, "numeric", 0)
        assert not fit.time and fit.value_at(100) == pytest.approx(2014)

    def test_years_along_y_stay_numbers(self):
        words = self.years(["2014", "2016", "2018", "2020", "2022"], [100, 250, 400, 550, 700])
        for w in words:                                  # a column of labels: the position runs along y
            w.px, w.py = 50, w.px
        fits, _ = _fits(words, self.frame, 1, None, "auto", False)
        assert not _choose(fits, "auto", 1).time

    def test_iso_months_are_time_without_being_years(self):
        words = self.years(["2020-01", "2020-02", "2020-03", "2020-04"], [100, 230, 370, 500])
        words[1].px += 8      # the labels are not exactly where a month grid puts them; a fit still agrees
        fits, _ = _fits(words, self.frame, 0, None, "auto", False)
        fit = _choose(fits, "auto", 0)
        assert fit.time and not fit.years

    def test_time_only_ignores_numbers(self):
        words = [Word(t, 90, x + self.pad, 50, 20, 14) for t, x in zip(["0", "5", "10"], [100, 300, 500])]
        fits, _ = _fits(words, self.frame, 0, None, "time", False)
        assert fits == []

    def test_ambiguous_slash_dates_pick_the_reading_that_fits(self):
        # 03/04/2020, 03/05/2020 ... : month first (Mar 4, Mar 5) is evenly spaced, day first is not
        words = [Word(t, 90, x + self.pad, 50, 80, 14) for t, x in
                 zip(["03/04/2020", "03/05/2020", "03/06/2020", "03/07/2020"], [100, 200, 300, 400])]
        fits, _ = _fits(words, self.frame, 0, None, "auto", False)
        fit = _choose(fits, "auto", 0)
        assert fit.time and fit.used == 4 and fit.rms < 0.5
