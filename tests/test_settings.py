"""Tests for juxt/settings.py, focused on the highlight format parser."""
from __future__ import annotations

import pytest

from juxt.settings import (
    DEFAULT_HIGHLIGHT,
    DEFAULT_HIGHLIGHT_CANDIDATES,
    load_settings,
    parse_highlight,
)


class TestParseHighlight:
    def test_default_spec(self):
        hl = parse_highlight(DEFAULT_HIGHLIGHT)
        assert (hl.color, hl.prefix, hl.suffix, hl.raw) == ("accent", "", "", None)

    def test_delimiters(self):
        hl = parse_highlight(DEFAULT_HIGHLIGHT_CANDIDATES)
        assert (hl.color, hl.prefix, hl.suffix) == ("accent", "[", "]")

    def test_old_defaults_follow_the_theme_accent(self):
        """Settings files written before themes hold the old defaults
        verbatim; they must not pin the dark theme's blue on a light one."""
        assert parse_highlight("#6af:{}").color == "accent"
        hl = parse_highlight("#6af:[{}]")
        assert (hl.color, hl.prefix, hl.suffix) == ("accent", "[", "]")

    def test_an_explicit_colour_is_kept(self):
        assert parse_highlight("#6af:<{}>").color == "#6af"

    def test_style_flags(self):
        hl = parse_highlight("bold italic underline #f80:» {} «")
        assert (hl.bold, hl.italic, hl.underline) == (True, True, True)
        assert (hl.color, hl.prefix, hl.suffix) == ("#f80", "» ", " «")

    def test_colour_name(self):
        assert parse_highlight("red:{}").color == "red"

    def test_template_only(self):
        hl = parse_highlight("[{}]")
        assert hl.color is None and (hl.prefix, hl.suffix) == ("[", "]")

    def test_angle_brackets_are_delimiters_not_markup(self):
        hl = parse_highlight("#0f0:<{}>")
        assert hl.raw is None and (hl.prefix, hl.suffix) == ("<", ">")

    def test_html_marker_gives_raw_template(self):
        hl = parse_highlight('html:<b>[{}]</b>')
        assert hl.raw == "<b>[{}]</b>"

    def test_missing_placeholder_falls_back(self):
        assert parse_highlight("#6af:no-placeholder").spec == DEFAULT_HIGHLIGHT

    def test_fallback_is_configurable(self):
        hl = parse_highlight("broken", DEFAULT_HIGHLIGHT_CANDIDATES)
        assert hl.spec == DEFAULT_HIGHLIGHT_CANDIDATES

    def test_unknown_style_token_is_treated_as_template(self):
        hl = parse_highlight("12px solid:{}")   # not a colour, not a flag
        assert hl.color is None
        assert (hl.prefix, hl.suffix) == ("12px solid:", "")

    def test_bare_word_is_taken_as_a_colour_name(self):
        assert parse_highlight("darkorange:{}").color == "darkorange"


class TestLoadHighlightSettings:
    def _write(self, tmp_path, body: str):
        path = tmp_path / "settings.yaml"
        path.write_text(body, encoding="utf-8")
        return path

    def test_defaults_when_file_is_created(self, tmp_path):
        s = load_settings(tmp_path / "settings.yaml")
        assert s.highlight.spec == DEFAULT_HIGHLIGHT
        assert s.highlight_candidates.spec == DEFAULT_HIGHLIGHT_CANDIDATES

    def test_generated_file_round_trips(self, tmp_path):
        path = tmp_path / "settings.yaml"
        load_settings(path)                      # writes the default template
        s = load_settings(path)                  # reads it back
        assert s.highlight.spec == DEFAULT_HIGHLIGHT
        assert s.highlight_candidates.spec == DEFAULT_HIGHLIGHT_CANDIDATES

    def test_per_context_specs(self, tmp_path):
        path = self._write(tmp_path, 'highlight:\n'
                                     '  selected: "red:{}"\n'
                                     '  candidates: "bold:<{}>"\n')
        s = load_settings(path)
        assert s.highlight.color == "red"
        assert s.highlight_candidates.bold and s.highlight_candidates.prefix == "<"

    def test_single_string_sets_both(self, tmp_path):
        path = self._write(tmp_path, 'highlight: "#f80:«{}»"\n')
        s = load_settings(path)
        assert s.highlight.spec == s.highlight_candidates.spec == "#f80:«{}»"

    def test_missing_section_is_appended(self, tmp_path):
        path = self._write(tmp_path, "seek:\n  greedy: false\n")
        load_settings(path)
        assert "highlight:" in path.read_text(encoding="utf-8")

    def test_invalid_spec_keeps_defaults(self, tmp_path):
        path = self._write(tmp_path, 'highlight:\n  candidates: "nonsense"\n')
        s = load_settings(path)
        assert s.highlight_candidates.spec == DEFAULT_HIGHLIGHT_CANDIDATES


class TestLoadSidebarSettings:
    def _write(self, tmp_path, body: str):
        path = tmp_path / "settings.yaml"
        path.write_text(body, encoding="utf-8")
        return path

    def test_defaults_when_file_is_created(self, tmp_path):
        s = load_settings(tmp_path / "settings.yaml")
        assert s.sidebar_separator == "  "
        assert s.sidebar_list_larger_than == 20

    def test_custom_values(self, tmp_path):
        path = self._write(
            tmp_path,
            "sidebar:\n"
            "  value_list:\n"
            "    separator: ' | '\n"
            "    list_larger_than: 8\n",
        )
        s = load_settings(path)
        assert s.sidebar_separator == " | "
        assert s.sidebar_list_larger_than == 8

    def test_missing_section_is_appended(self, tmp_path):
        path = self._write(tmp_path, "seek:\n  greedy: false\n")
        load_settings(path)
        assert "sidebar:" in path.read_text(encoding="utf-8")

    def test_partial_override_keeps_other_default(self, tmp_path):
        path = self._write(
            tmp_path, "sidebar:\n  value_list:\n    list_larger_than: 5\n"
        )
        s = load_settings(path)
        assert s.sidebar_list_larger_than == 5
        assert s.sidebar_separator == "  "


class TestSeekFuzzy:
    def test_defaults_to_on(self, tmp_path):
        from juxt.settings import load_settings

        p = tmp_path / "settings.yaml"
        p.write_text("seek:\n  greedy: true\n", encoding="utf-8")
        assert load_settings(p, write=False).seek_fuzzy is True

    def test_can_be_switched_off(self, tmp_path):
        from juxt.settings import load_settings

        p = tmp_path / "settings.yaml"
        p.write_text("seek:\n  fuzzy: false\n", encoding="utf-8")
        assert load_settings(p, write=False).seek_fuzzy is False

    def test_greedy_is_read_alongside_it(self, tmp_path):
        from juxt.settings import load_settings

        p = tmp_path / "settings.yaml"
        p.write_text("seek:\n  greedy: false\n  fuzzy: false\n", encoding="utf-8")
        s = load_settings(p, write=False)
        assert (s.seek_greedy, s.seek_fuzzy) == (False, False)

    def test_generated_template_documents_it(self, tmp_path):
        from juxt.settings import ensure_settings_file

        p = ensure_settings_file(tmp_path / "settings.yaml")
        assert "fuzzy: true" in p.read_text(encoding="utf-8")


class TestSidebarCopy:
    def _load(self, tmp_path, body):
        from juxt.settings import load_settings

        p = tmp_path / "settings.yaml"
        p.write_text(body, encoding="utf-8")
        return load_settings(p, write=False)

    def test_defaults_to_selected(self, tmp_path):
        assert self._load(tmp_path, "seek:\n  greedy: true\n").sidebar_copy == "selected"

    def test_selected_is_read(self, tmp_path):
        assert self._load(tmp_path, "sidebar:\n  copy: selected\n").sidebar_copy == "selected"

    def test_unquoted_off_survives_yaml_reading_it_as_false(self, tmp_path):
        assert self._load(tmp_path, "sidebar:\n  copy: off\n").sidebar_copy == "off"

    def test_quoted_off_is_read(self, tmp_path):
        assert self._load(tmp_path, 'sidebar:\n  copy: "off"\n').sidebar_copy == "off"

    def test_unknown_value_falls_back_to_selected(self, tmp_path):
        assert self._load(tmp_path, "sidebar:\n  copy: always\n").sidebar_copy == "selected"

    def test_other_sidebar_options_are_unaffected(self, tmp_path):
        s = self._load(tmp_path, "sidebar:\n  copy: off\n  dim_missing: true\n")
        assert (s.sidebar_copy, s.dim_missing) == ("off", True)

    def test_missing_is_marked_unless_turned_off(self, tmp_path):
        """A ragged cube is the common case, so the marking is on by default."""
        assert self._load(tmp_path, "sidebar:\n  copy: off\n").dim_missing is True
        assert self._load(tmp_path, "sidebar:\n  dim_missing: false\n").dim_missing is False

    def test_missing_style(self, tmp_path):
        assert self._load(tmp_path, "sidebar:\n  copy: off\n").missing_style == "dim"
        for word in ("strikethrough", "strike", "line-through"):
            s = self._load(tmp_path, f"sidebar:\n  missing_style: {word}\n")
            assert s.missing_style == "strikethrough"

    def test_an_unknown_missing_style_falls_back_to_dim(self, tmp_path, caplog):
        with caplog.at_level("WARNING"):
            s = self._load(tmp_path, "sidebar:\n  missing_style: sparkles\n")
        assert s.missing_style == "dim"
        assert "missing_style" in caplog.text

    def test_loading_defaults(self, tmp_path):
        s = self._load(tmp_path, "seek:\n  greedy: true\n")
        assert (s.loading_threads, s.remote_cache_days) == (0, 7.0)

    def test_loading_settings(self, tmp_path):
        s = self._load(tmp_path, "loading:\n  threads: 4\n  remote_cache_days: 0\n")
        assert (s.loading_threads, s.remote_cache_days) == (4, 0.0)

    def test_pattern_subset_defaults_to_smart(self, tmp_path):
        assert self._load(tmp_path, "seek:\n  greedy: true\n").pattern_subset == "smart"

    @pytest.mark.parametrize("mode", ["smart", "keep", "ignore", "gui", "cli"])
    def test_pattern_subset_modes(self, tmp_path, mode):
        assert self._load(tmp_path, f"pattern:\n  subset: {mode}\n").pattern_subset == mode

    def test_invalid_pattern_subset_falls_back_to_smart(self, tmp_path):
        assert self._load(tmp_path, "pattern:\n  subset: maybe\n").pattern_subset == "smart"

    def test_completion_order_defaults_to_grouped(self, tmp_path):
        assert self._load(tmp_path, "seek:\n  greedy: true\n").completion_order == "grouped"

    @pytest.mark.parametrize("order", ["grouped", "alphabetical", "Alphabetical"])
    def test_completion_orders(self, tmp_path, order):
        s = self._load(tmp_path, f"completion:\n  order: {order}\n")
        assert s.completion_order == order.lower()

    def test_invalid_completion_order_falls_back_to_grouped(self, tmp_path, caplog):
        with caplog.at_level("WARNING"):
            s = self._load(tmp_path, "completion:\n  order: shuffled\n")
        assert s.completion_order == "grouped" and "completion.order" in caplog.text

    def test_completion_section_is_in_the_template_and_added_to_old_files(self, tmp_path):
        from juxt.settings import _SECTION_TEMPLATES, _TEMPLATE, load_settings

        assert "completion:\n  order: grouped" in _TEMPLATE
        assert "completion:\n  order: grouped" in _SECTION_TEMPLATES["completion"]
        old = tmp_path / "settings.yaml"
        old.write_text("seek:\n  greedy: true\n", encoding="utf-8")
        load_settings(old)                       # appends the sections it lacks
        assert "completion:\n  order: grouped" in old.read_text(encoding="utf-8")

    def test_sidebar_opens_by_default(self, tmp_path):
        assert self._load(tmp_path, "seek:\n  greedy: true\n").sidebar_open is True

    def test_sidebar_open_can_be_turned_off(self, tmp_path):
        assert self._load(tmp_path, "sidebar:\n  open: false\n").sidebar_open is False

    def test_generated_template_documents_it(self, tmp_path):
        from juxt.settings import ensure_settings_file

        text = ensure_settings_file(tmp_path / "settings.yaml").read_text(encoding="utf-8")
        assert "copy: selected" in text


class TestModifierSwap:
    def test_defaults_to_off(self, tmp_path):
        from juxt.settings import load_settings

        p = tmp_path / "settings.yaml"
        p.write_text("seek:\n  greedy: true\n", encoding="utf-8")
        assert load_settings(p, write=False).swap_modifiers is False

    def test_can_be_switched_on(self, tmp_path):
        from juxt.settings import load_settings

        p = tmp_path / "settings.yaml"
        p.write_text("modifiers:\n  swap: true\n", encoding="utf-8")
        assert load_settings(p, write=False).swap_modifiers is True

    def test_generated_template_documents_it(self, tmp_path):
        from juxt.settings import ensure_settings_file

        text = ensure_settings_file(tmp_path / "settings.yaml").read_text(encoding="utf-8")
        assert "modifiers:" in text and "swap: false" in text

    def test_missing_section_is_appended_to_an_existing_file(self, tmp_path):
        from juxt.settings import load_settings

        p = tmp_path / "settings.yaml"
        p.write_text("seek:\n  greedy: true\n", encoding="utf-8")
        load_settings(p)
        assert "modifiers:" in p.read_text(encoding="utf-8")
