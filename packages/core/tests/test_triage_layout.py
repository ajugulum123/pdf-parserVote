"""Tests for the Tier 1 image-to-text layout check."""

from pdf_extract_core.triage.layout import image_text_ratio


def test_no_image_is_zero() -> None:
    assert image_text_ratio(image_area=0.0, text_area=500.0) == 0.0


def test_balanced_page() -> None:
    assert image_text_ratio(image_area=200.0, text_area=100.0) == 2.0


def test_all_image_no_text_is_large_and_finite() -> None:
    # Denominator is floored at 1.0, so an all-image page yields a big finite ratio.
    ratio = image_text_ratio(image_area=500000.0, text_area=0.0)
    assert ratio == 500000.0
