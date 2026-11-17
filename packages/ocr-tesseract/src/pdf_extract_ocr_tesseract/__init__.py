"""Tesseract OCR adapter for pdf-extract.

A concrete :class:`~pdf_extract_core.adapters.ocr.OcrEngine` implemented over the
Tesseract binary. See :mod:`pdf_extract_ocr_tesseract.engine`.
"""

from pdf_extract_ocr_tesseract.engine import (
    ENGINE_NAME,
    ENV_TESSERACT_CMD,
    TesseractOcrEngine,
    parse_tesseract_version,
    parse_tsv,
    resolve_cmd,
    tesseract_available,
)

__version__ = "0.1.0"

__all__ = [
    "ENGINE_NAME",
    "ENV_TESSERACT_CMD",
    "TesseractOcrEngine",
    "__version__",
    "parse_tesseract_version",
    "parse_tsv",
    "resolve_cmd",
    "tesseract_available",
]
