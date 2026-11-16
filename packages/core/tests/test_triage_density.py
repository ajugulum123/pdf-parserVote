"""Tests for the Tier 1 density checks."""

from pdf_extract_core.triage.density import char_count, text_density


def test_char_count_ignores_whitespace() -> None:
    assert char_count("") == 0
    assert char_count("  \n\t ") == 0
    assert char_count("abc") == 3
    assert char_count("a b\nc") == 3


def test_text_density_is_fraction_of_page() -> None:
    assert text_density(text_area=100.0, page_area=400.0) == 0.25


def test_text_density_clamps_and_guards_zero_area() -> None:
    assert text_density(text_area=10.0, page_area=0.0) == 0.0
    assert text_density(text_area=500.0, page_area=400.0) == 1.0
    assert text_density(text_area=0.0, page_area=400.0) == 0.0
