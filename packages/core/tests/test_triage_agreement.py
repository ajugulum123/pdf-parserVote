"""Tests for the Tier 2 text-layer vs OCR agreement check."""

from pdf_extract_core.triage.agreement import text_similarity


def test_identical_text() -> None:
    assert text_similarity("Invoice total 1250", "invoice   TOTAL 1250") == 1.0


def test_both_empty_is_identical() -> None:
    assert text_similarity("", "   ") == 1.0


def test_one_empty_is_zero() -> None:
    assert text_similarity("Invoice total", "") == 0.0
    assert text_similarity("", "Invoice total") == 0.0


def test_disagreement_scores_low() -> None:
    # A plausible-looking but wrong text layer against the true OCR text.
    similarity = text_similarity("lnvolce totaI I25O", "Invoice total 1250")
    assert 0.0 < similarity < 0.8


def test_partial_overlap_between_zero_and_one() -> None:
    similarity = text_similarity("the quick brown fox", "the quick red fox")
    assert 0.5 < similarity < 1.0
