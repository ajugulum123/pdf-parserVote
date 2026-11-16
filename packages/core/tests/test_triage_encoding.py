"""Tests for the Tier 1 encoding-damage checks."""

from pdf_extract_core.triage.encoding import (
    broken_ligature_rate,
    odd_unicode_rate,
    replacement_char_rate,
)


def test_replacement_char_rate() -> None:
    assert replacement_char_rate("clean text") == 0.0
    assert replacement_char_rate("") == 0.0
    # 2 replacement chars out of 4 non-space chars.
    assert replacement_char_rate("a� b�") == 0.5


def test_odd_unicode_rate_flags_pua_and_controls() -> None:
    assert odd_unicode_rate("normal business text") == 0.0
    # Private-use-area glyph + a control char, out of 4 non-space chars.
    assert odd_unicode_rate("ab\x01") == 0.5
    # Ordinary whitespace controls do not count.
    assert odd_unicode_rate("a\tb\nc") == 0.0


def test_broken_ligature_rate_counts_cid_markers() -> None:
    assert broken_ligature_rate("plain words only") == 0.0
    text = "(cid:34)(cid:12)"  # all 16 chars are inside cid markers
    assert broken_ligature_rate(text) == 1.0


def test_broken_ligature_rate_counts_presentation_forms() -> None:
    # Two lone ligature presentation forms among some text.
    text = "oﬁﬂo"
    assert 0.0 < broken_ligature_rate(text) <= 1.0
