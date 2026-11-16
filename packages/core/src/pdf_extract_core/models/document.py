"""Document and page types, plus the content-hash document ID.

A :class:`Document` is identified by the SHA-256 of its raw PDF bytes, which gives
free deduplication and lines up with content-addressed blob storage. Each
:class:`Page` records the rendered image's dimensions and DPI so point/pixel
conversions are reproducible, the text-layer text, an optional :class:`OcrResult`,
and an optional :class:`TriageResult`.
"""

import hashlib
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.geometry import BoundingBox

_HASH_CHUNK = 1 << 20  # 1 MiB


def document_id(pdf_bytes: bytes) -> str:
    """Return the content-hash document ID for a PDF, as ``sha256:<hexdigest>``."""
    digest = hashlib.sha256()
    for start in range(0, len(pdf_bytes), _HASH_CHUNK):
        digest.update(pdf_bytes[start : start + _HASH_CHUNK])
    return f"sha256:{digest.hexdigest()}"


class TriageBand(StrEnum):
    """Per-page triage outcome (Phase 2 computes it; here it is only carried)."""

    CLEAN = "clean"
    MESSY = "messy"
    UNCERTAIN = "uncertain"


class TriageResult(BaseModel):
    """The triage decision for a single page, with the signals behind it."""

    model_config = ConfigDict(frozen=True)

    band: TriageBand
    score: float
    signals: dict[str, float] = Field(default_factory=dict)
    reason: str = ""


class OcrWord(BaseModel):
    """One recognized word with its location and confidence."""

    model_config = ConfigDict(frozen=True)

    text: str
    bbox: BoundingBox
    confidence: float = Field(ge=0.0, le=1.0)


class OcrResult(BaseModel):
    """The OCR output for a page: words with boxes and confidence."""

    model_config = ConfigDict(frozen=True)

    words: tuple[OcrWord, ...] = ()

    @property
    def text(self) -> str:
        """Space-joined recognized text, in reading order as returned by the engine."""
        return " ".join(word.text for word in self.words)

    @property
    def mean_confidence(self) -> float:
        """Mean word confidence, or ``0.0`` when there are no words."""
        if not self.words:
            return 0.0
        return sum(word.confidence for word in self.words) / len(self.words)


class Page(BaseModel):
    """A single page of a document."""

    model_config = ConfigDict(frozen=True)

    page_number: int = Field(ge=1)
    image_key: str | None = None
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    dpi: int = Field(gt=0)
    text_layer: str = ""
    ocr: OcrResult | None = None
    triage: TriageResult | None = None


class Document(BaseModel):
    """A PDF under extraction, identified by its content hash."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    client_id: str
    pdf_key: str | None = None
    pages: tuple[Page, ...]
    created_at: datetime

    @property
    def page_count(self) -> int:
        return len(self.pages)
