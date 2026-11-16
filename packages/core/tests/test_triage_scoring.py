"""Tests for the triage scorer: indicators, logistic score, bands and Tier-2 trigger."""

import pytest

from pdf_extract_core.models.document import TriageBand
from pdf_extract_core.triage import scoring
from pdf_extract_core.triage.scoring import TriageConfig, band_for, needs_tier2, score
from pdf_extract_core.triage.signals import TriageSignals


def test_clean_signals_score_low_and_band_clean() -> None:
    sig = TriageSignals(
        char_count=400,
        dict_word_share=0.9,
        replacement_char_rate=0.0,
        odd_unicode_rate=0.0,
        broken_ligature_rate=0.0,
        text_density=0.1,
        image_text_ratio=0.0,
        fonts_missing_tounicode_share=0.0,
    )
    result = score(sig)
    assert result.band is TriageBand.CLEAN
    assert result.score < 0.35
    assert result.signals["char_count"] == 400.0


def test_scanned_signals_score_high_and_band_messy() -> None:
    sig = TriageSignals(
        char_count=0,
        dict_word_share=1.0,
        replacement_char_rate=0.0,
        odd_unicode_rate=0.0,
        broken_ligature_rate=0.0,
        text_density=0.0,
        image_text_ratio=500000.0,
        fonts_missing_tounicode_share=0.0,
    )
    result = score(sig)
    assert result.band is TriageBand.MESSY
    assert result.score >= 0.6


def test_broken_encoding_is_messy() -> None:
    sig = TriageSignals(
        char_count=240,
        dict_word_share=0.3,
        replacement_char_rate=0.0,
        odd_unicode_rate=0.0,
        broken_ligature_rate=0.6,
    )
    assert score(sig).band is TriageBand.MESSY


def test_indicators_normalize_to_unit_interval() -> None:
    sig = TriageSignals(
        char_count=0,
        dict_word_share=0.0,
        replacement_char_rate=1.0,
        odd_unicode_rate=1.0,
        broken_ligature_rate=1.0,
        text_density=0.0,
        image_text_ratio=1e9,
        fonts_missing_tounicode_share=1.0,
        ocr_low_confidence_share=1.0,
        text_ocr_similarity=0.0,
    )
    inds = scoring.indicators(sig, TriageConfig())
    assert set(inds) == set(TriageConfig().weights)
    assert all(0.0 <= v <= 1.0 for v in inds.values())


def test_missing_signals_are_omitted_from_indicators() -> None:
    inds = scoring.indicators(TriageSignals(char_count=400), TriageConfig())
    assert set(inds) == {scoring.LOW_TEXT}


def test_band_boundaries() -> None:
    config = TriageConfig(clean_threshold=0.35, messy_threshold=0.6)
    assert band_for(0.34, config) is TriageBand.CLEAN
    assert band_for(0.35, config) is TriageBand.UNCERTAIN
    assert band_for(0.59, config) is TriageBand.UNCERTAIN
    assert band_for(0.60, config) is TriageBand.MESSY


def test_messy_bias_via_config() -> None:
    # Lowering the messy threshold pushes a borderline page from uncertain to messy,
    # without changing the score itself.
    sig = TriageSignals(char_count=40, dict_word_share=0.6)
    default = score(sig, TriageConfig())
    assert default.band is TriageBand.UNCERTAIN
    biased = score(sig, TriageConfig(messy_threshold=default.score - 0.05, clean_threshold=0.2))
    assert biased.score == pytest.approx(default.score)
    assert biased.band is TriageBand.MESSY


def test_needs_tier2_triggers_on_uncertain_and_near_edges() -> None:
    config = TriageConfig(clean_threshold=0.35, messy_threshold=0.6, tier2_margin=0.1)
    assert needs_tier2(0.47, config) is True  # squarely uncertain
    assert needs_tier2(0.30, config) is True  # within margin below clean threshold
    assert needs_tier2(0.10, config) is False  # confidently clean -> no OCR
    assert needs_tier2(0.95, config) is False  # confidently messy -> no OCR needed


def test_custom_weights_change_the_score() -> None:
    sig = TriageSignals(char_count=0)
    zero = score(sig, TriageConfig(weights={scoring.LOW_TEXT: 0.0}))
    heavy = score(sig, TriageConfig(weights={scoring.LOW_TEXT: 10.0}))
    assert heavy.score > zero.score


def test_reason_names_top_signals() -> None:
    sig = TriageSignals(char_count=0, image_text_ratio=1e6)
    result = score(sig)
    assert "band=messy" in result.reason
    assert scoring.LOW_TEXT in result.reason
