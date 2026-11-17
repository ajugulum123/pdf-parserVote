"""The retrieval router: structured questions to SQL, unstructured to RAG.

A question is classified into one of three kinds and routed:

- **structured** ("how much", "how many", totals, counts, date ranges) → SQL over the
  extracted business columns of ``documents``;
- **unstructured** ("what does ... say", "explain", "which clause") → RAG: embed the query
  and similarity-search chunks, citing page and bounding box;
- **mixed** (both signals) → run both paths.

Every path filters by client first — structured SQL has an explicit client predicate on
top of row-level security, and RAG search is client-bound — so one client's data can
never appear in another's answer.
"""

import re
from collections.abc import Sequence
from datetime import date

import asyncpg

from pdf_extract_storage_supabase.chunks import ChunkStore
from pdf_extract_storage_supabase.db import Database
from pdf_extract_storage_supabase.interface import QueryEmbedder
from pdf_extract_storage_supabase.models import (
    ChunkMatch,
    QuestionKind,
    RetrievalAnswer,
    StructuredRow,
)

_STRUCTURED_PATTERNS = (
    r"\bhow much\b",
    r"\bhow many\b",
    r"\btotal\b",
    r"\bsum\b",
    r"\bcount\b",
    r"\bnumber of\b",
    r"\baverage\b",
    r"\bamount\b",
    r"\binvoiced?\b",
    r"\bspent\b",
    r"\bowe[ds]?\b",
    r"\bbetween\b.+\band\b",
    r"\bin q[1-4]\b",
)

_UNSTRUCTURED_PATTERNS = (
    r"\bwhat (?:does|do)\b",
    r"\bexplain\b",
    r"\bdescribe\b",
    r"\bmention(?:s|ed)?\b",
    r"\bclause\b",
    r"\bterms?\b",
    r"\bsays?\b",
    r"\bsummar(?:y|ize|ise)\b",
    r"\bwhy\b",
    r"\bwhich (?:says|states|covers)\b",
)


def _matches_any(text: str, patterns: Sequence[str]) -> bool:
    return any(re.search(p, text) for p in patterns)


def classify_question(question: str) -> QuestionKind:
    """Classify ``question`` as structured, unstructured or mixed (keyword heuristics)."""
    text = question.lower()
    structured = _matches_any(text, _STRUCTURED_PATTERNS)
    unstructured = _matches_any(text, _UNSTRUCTURED_PATTERNS)
    if structured and unstructured:
        return QuestionKind.MIXED
    if structured:
        return QuestionKind.STRUCTURED
    # Unstructured is the safe default for an unclassified question (RAG is general).
    return QuestionKind.UNSTRUCTURED


class RetrievalRouter:
    """Routes a question to SQL and/or RAG, always scoped to one client."""

    def __init__(
        self,
        database: Database,
        client_id: str,
        embedder: QueryEmbedder,
        *,
        chunk_store: ChunkStore | None = None,
    ) -> None:
        self._db = database
        self._client_id = client_id
        self._embedder = embedder
        self._chunks = chunk_store or ChunkStore(database, client_id)

    async def answer(
        self,
        question: str,
        *,
        document_type: str | None = None,
        vendor: str | None = None,
        since: date | None = None,
        until: date | None = None,
        limit: int = 5,
    ) -> RetrievalAnswer:
        """Classify ``question`` and return the structured rows and/or cited chunks."""
        kind = classify_question(question)
        rows: tuple[StructuredRow, ...] = ()
        matches: tuple[ChunkMatch, ...] = ()
        if kind in (QuestionKind.STRUCTURED, QuestionKind.MIXED):
            rows = await self._structured_rows(
                document_type=document_type, vendor=vendor, since=since, until=until
            )
        if kind in (QuestionKind.UNSTRUCTURED, QuestionKind.MIXED):
            query_vector = await self._embedder.embed_query(question)
            matches = await self._chunks.search(
                query_vector,
                document_type=document_type,
                vendor=vendor,
                since=since,
                until=until,
                limit=limit,
            )
        return RetrievalAnswer(kind=kind, rows=rows, matches=matches)

    async def _structured_rows(
        self,
        *,
        document_type: str | None,
        vendor: str | None,
        since: date | None,
        until: date | None,
    ) -> tuple[StructuredRow, ...]:
        query = """
            SELECT document_id, vendor, document_type, issue_date, total_amount, currency
            FROM documents
            WHERE ($1::text IS NULL OR document_type = $1)
              AND ($2::text IS NULL OR vendor = $2)
              AND ($3::date IS NULL OR issue_date >= $3)
              AND ($4::date IS NULL OR issue_date <= $4)
            ORDER BY issue_date NULLS LAST, document_id
        """
        async with self._db.client_tx(self._client_id) as conn:
            rows = await conn.fetch(query, document_type, vendor, since, until)
        return tuple(_row_to_structured(row) for row in rows)


def _row_to_structured(row: asyncpg.Record) -> StructuredRow:
    return StructuredRow(
        document_id=row["document_id"],
        vendor=row["vendor"],
        document_type=row["document_type"],
        issue_date=row["issue_date"],
        total_amount=row["total_amount"],
        currency=row["currency"],
    )
