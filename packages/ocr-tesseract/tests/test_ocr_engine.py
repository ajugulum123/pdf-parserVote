"""End-to-end checks that drive the real Tesseract binary on a committed fixture image.

These skip cleanly when Tesseract is absent. The fixture renders ``INVOICE 12345`` as
black text on white; it is committed (not regenerated) so the OCR input is byte-identical
on every machine.
"""

import asyncio
from pathlib import Path

import pytest

from pdf_extract_core.adapters.ocr import OcrEngine
from pdf_extract_core.models.document import OcrResult
from pdf_extract_core.models.geometry import CoordSpace
from pdf_extract_ocr_tesseract import ENGINE_NAME, TesseractOcrEngine, tesseract_available

_FIXTURE = Path(__file__).parent / "fixtures" / "sample_line.png"

pytestmark = pytest.mark.skipif(not tesseract_available(), reason="tesseract binary not available")


def test_engine_is_structurally_an_ocr_engine() -> None:
    assert isinstance(TesseractOcrEngine(), OcrEngine)


def test_engine_version_reports_tesseract() -> None:
    version = TesseractOcrEngine().engine_version()
    assert version.name == ENGINE_NAME
    # A dotted release string such as "5.5.1".
    assert version.version[0].isdigit()


def test_ocr_reads_fixture_words_boxes_and_confidence() -> None:
    result = asyncio.run(TesseractOcrEngine().ocr(_FIXTURE.read_bytes()))

    assert isinstance(result, OcrResult)
    assert result.text.split() == ["INVOICE", "12345"]
    assert result.mean_confidence > 0.5
    for word in result.words:
        assert word.bbox.space is CoordSpace.IMAGE_PX
        assert word.bbox.width > 0 and word.bbox.height > 0
        assert 0.0 <= word.confidence <= 1.0


def test_ocr_on_blank_image_returns_no_words() -> None:
    blank = b"P5\n20 20\n255\n" + b"\xff" * (20 * 20)  # white PGM, no text
    result = asyncio.run(TesseractOcrEngine().ocr(blank))
    assert result.words == ()
    assert result.mean_confidence == 0.0
