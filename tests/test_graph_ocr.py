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
from juxt.graph_ocr import (OcrError, fit_axis, find_tesseract, ocr_words, parse_number,
                            parse_tsv, trim_bottom_ticks, trim_left_ticks)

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
    def test_words_are_mapped_back_to_image_pixels(self):
        # left/top/width/height are in the enlarged strip, which has graph_ocr.PAD around it
        pad, scale = graph_ocr.PAD, 3
        tsv = "\n".join([HEADER, tsv_word("20", pad + 30, pad + 60, 30, 36)])
        (w,) = parse_tsv(tsv, 100, 50, scale)
        assert w.text == "20" and w.conf == 96
        assert (w.cx, w.cy) == pytest.approx((100 + 45 / 3, 50 + 78 / 3))

    def test_only_words_with_text_are_kept(self):
        tsv = "\n".join([HEADER, tsv_word("", 1, 1, 1, 1), tsv_word("block", 1, 1, 1, 1, level=2),
                         "garbage", tsv_word("5", 20, 20, 10, 10)])
        assert [w.text for w in parse_tsv(tsv, 0, 0, 1)] == ["5"]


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
        pad = graph_ocr.PAD
        tsv = "\n".join([HEADER, tsv_word("20", pad + 30, pad + 60, 30, 36)])
        fake_tesseract(tmp_path / "bin", tsv)
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))
        (w,) = ocr_words(find_tesseract(), self.png(), 100, 50, 3)
        assert w.text == "20" and (w.cx, w.cy) == pytest.approx((115, 76))

    def test_a_failing_program_is_reported(self, tmp_path, monkeypatch):
        fake_tesseract(tmp_path / "bin", code=3)
        monkeypatch.setenv("PATH", str(tmp_path / "bin"))
        with pytest.raises(OcrError, match="failed"):
            ocr_words(find_tesseract(), self.png(), 0, 0, 1)

    def test_a_missing_program_is_reported(self, tmp_path):
        with pytest.raises(OcrError, match="could not run"):
            ocr_words(str(tmp_path / "no-such-tesseract"), self.png(), 0, 0, 1)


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
