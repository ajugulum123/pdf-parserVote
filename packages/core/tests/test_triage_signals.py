"""Tests for the signal container and its incremental builders."""

import pytest

from pdf_extract_core.models.document import OcrResult, OcrWord
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.triage import signals
from pdf_extract_core.triage.fonts import FontInfo


def test_text_layer_signals_populate_only_text_fields() -> None:
    sig = signals.text_layer_signals("Invoice total 1250 due net 30 days")
    present = set(sig.as_mapping())
    assert present == {
        "char_count",
        "dict_word_share",
        "replacement_char_rate",
        "odd_unicode_rate",
        "broken_ligature_rate",
    }
    assert sig.image_text_ratio is None  # structure not measured yet


def test_as_mapping_drops_none_and_coerces_float() -> None:
    sig = signals.TriageSignals(char_count=12)
    mapping = sig.as_mapping()
    assert mapping == {"char_count": 12.0}
    assert isinstance(mapping["char_count"], float)


def test_add_structure_signals() -> None:
    base = signals.text_layer_signals("some clean words here on the page")
    fonts = [FontInfo(name="F", embedded=True, has_tounicode=True)]
    full = signals.add_structure_signals(
        base, text_area=100.0, page_area=1000.0, image_area=0.0, fonts=fonts
    )
    assert full.text_density == 0.1
    assert full.image_text_ratio == 0.0
    assert full.fonts_missing_tounicode_share == 0.0
    # Original text signals are preserved.
    assert full.char_count == base.char_count


def test_add_tier2_signals() -> None:
    base = signals.text_layer_signals("Invoice total 1250")
    box = BoundingBox(x0=0.0, y0=0.0, x1=1.0, y1=1.0)
    ocr = OcrResult(
        words=(
            OcrWord(text="Invoice", bbox=box, confidence=0.9),
            OcrWord(text="total", bbox=box, confidence=0.4),
            OcrWord(text="1250", bbox=box, confidence=0.95),
        )
    )
    full = signals.add_tier2_signals(base, text_layer="Invoice total 1250", ocr=ocr)
    assert full.ocr_mean_confidence is not None
    assert full.ocr_low_confidence_share == pytest.approx(1 / 3)
    assert full.text_ocr_similarity == 1.0


def test_merge_ignores_none() -> None:
    sig = signals.TriageSignals(char_count=10)
    merged = sig.merge(text_density=0.2, image_text_ratio=None)
    assert merged.text_density == 0.2
    assert merged.image_text_ratio is None
    assert merged.char_count == 10
