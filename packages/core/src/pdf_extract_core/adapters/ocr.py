"""The OCR engine adapter interface.

A concrete OCR engine (Tesseract first) lives in its own package and conforms to this
Protocol structurally — the core never imports an OCR SDK. Recognition is I/O/CPU-bound,
so :meth:`OcrEngine.ocr` is async (a CPU engine runs under a thread; a cloud engine is
network I/O). :meth:`engine_version` is a cheap, synchronous self-report used to pin the
version into the audit record.
"""

from typing import Protocol, runtime_checkable

from pdf_extract_core.models.audit import ComponentVersion
from pdf_extract_core.models.document import OcrResult


@runtime_checkable
class OcrEngine(Protocol):
    """Recognizes text, boxes and confidence from a rendered page image."""

    def engine_version(self) -> ComponentVersion:
        """Return the engine name and pinned version for the audit record."""
        ...

    async def ocr(self, page_image: bytes) -> OcrResult:
        """Recognize ``page_image`` (encoded image bytes) into an :class:`OcrResult`."""
        ...
