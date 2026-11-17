"""Domain types specific to Supabase storage and retrieval.

These sit alongside the core models: the business/query columns of the ``documents``
table (filled from extracted fields), the source-email provenance, the layout chunks that
feed pgvector, and the retrieval result shapes. Everything is Pydantic v2 and frozen.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.geometry import BoundingBox


class SourceEmail(BaseModel):
    """Provenance for a document that arrived by email, with auth-result verdicts."""

    model_config = ConfigDict(frozen=True)

    sender: str | None = None
    domain: str | None = None
    message_id: str | None = None
    spf: str | None = None
    dkim: str | None = None
    dmarc: str | None = None


class ExtractedSummary(BaseModel):
    """Denormalized, queryable business fields extracted from a document.

    These back the structured-question SQL path (totals, counts, date ranges, vendor
    filters). They are populated after extraction, so every field is optional.
    """

    model_config = ConfigDict(frozen=True)

    document_type: str | None = None
    vendor: str | None = None
    issue_date: date | None = None
    due_date: date | None = None
    total_amount: Decimal | None = None
    currency: str | None = None


class ChunkInput(BaseModel):
    """A layout chunk before embedding: text plus where it came from."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    page_number: int = Field(ge=1)
    text: str = Field(min_length=1)
    bbox: BoundingBox | None = None


class ChunkMatch(BaseModel):
    """A retrieved chunk with its similarity score and citation location."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    document_id: str
    page_number: int
    text: str
    score: float
    bbox: BoundingBox | None = None


class QuestionKind(StrEnum):
    """How the retrieval router classified a question."""

    STRUCTURED = "structured"
    UNSTRUCTURED = "unstructured"
    MIXED = "mixed"


class StructuredRow(BaseModel):
    """One row of a structured (SQL) answer over extracted document fields."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    vendor: str | None = None
    document_type: str | None = None
    issue_date: date | None = None
    total_amount: Decimal | None = None
    currency: str | None = None


class RetrievalAnswer(BaseModel):
    """The router's answer: the chosen path, SQL rows and/or cited chunk matches."""

    model_config = ConfigDict(frozen=True)

    kind: QuestionKind
    rows: tuple[StructuredRow, ...] = ()
    matches: tuple[ChunkMatch, ...] = ()
    created_at: datetime | None = None
