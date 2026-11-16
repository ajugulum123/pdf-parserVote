"""Tests for the Tier 2 OCR-confidence checks."""

from pdf_extract_core.models.document import OcrResult, OcrWord
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.triage.ocr_confidence import low_confidence_share, mean_confidence


def _ocr(*confidences: float) -> OcrResult:
    box = BoundingBox(x0=0.0, y0=0.0, x1=1.0, y1=1.0)
    return OcrResult(words=tuple(OcrWord(text="w", bbox=box, confidence=c) for c in confidences))


def test_empty_result() -> None:
    assert mean_confidence(OcrResult()) == 0.0
    assert low_confidence_share(OcrResult()) == 0.0


def test_mean_confidence() -> None:
    assert mean_confidence(_ocr(0.9, 0.7)) == 0.8


def test_low_confidence_share_uses_threshold() -> None:
    ocr = _ocr(0.9, 0.5, 0.4, 0.95)
    assert low_confidence_share(ocr, threshold=0.6) == 0.5
    assert low_confidence_share(ocr, threshold=0.95) == 0.75
