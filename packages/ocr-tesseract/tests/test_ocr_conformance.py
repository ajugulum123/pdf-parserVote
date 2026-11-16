"""Hold the Tesseract adapter to the shared OcrEngine conformance contract.

The binary-dependent checks skip cleanly when Tesseract is not installed; the structural
``isinstance`` check runs regardless, since the engine constructor never probes the binary.
"""

from pathlib import Path

import pytest

from pdf_extract_core.testing.conformance import OcrEngineConformance
from pdf_extract_ocr_tesseract import TesseractOcrEngine, tesseract_available

_FIXTURE = Path(__file__).parent / "fixtures" / "sample_line.png"


def _skip_without_binary() -> None:
    if not tesseract_available():
        pytest.skip("tesseract binary not available")


class TestTesseractConformance(OcrEngineConformance):
    def make_ocr_engine(self) -> TesseractOcrEngine:
        return TesseractOcrEngine()

    def ocr_input(self) -> bytes:
        return _FIXTURE.read_bytes()

    def test_engine_version(self) -> None:
        _skip_without_binary()
        super().test_engine_version()

    def test_ocr_returns_result(self) -> None:
        _skip_without_binary()
        super().test_ocr_returns_result()
