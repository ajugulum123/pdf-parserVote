"""The pgvector chunk store: persist layout chunks and search them by similarity.

Chunks are embedded outside the database (by the embedding adapter) and stored here with
their embedding model and version, so re-embedding can be targeted. Search always filters
by client first (row-level security plus an explicit predicate), then by document type,
vendor and date when given, and only then ranks by vector similarity — so a query can
never reach another client's chunks, and the expensive similarity step runs on the
smallest candidate set.
"""

from collections.abc import Sequence
from datetime import date

import asyncpg

from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_storage_supabase.db import Database
from pdf_extract_storage_supabase.interface import EmbeddingLabel
from pdf_extract_storage_supabase.models import ChunkInput, ChunkMatch


def vector_literal(vector: Sequence[float]) -> str:
    """Render a vector as the pgvector text form ``[v1,v2,...]`` for a ``::vector`` cast."""
    return "[" + ",".join(repr(float(v)) for v in vector) + "]"


class ChunkStore:
    """Stores and similarity-searches document chunks, bound to one client for RLS."""

    def __init__(self, database: Database, client_id: str) -> None:
        self._db = database
        self._client_id = client_id

    async def add_chunks(
        self,
        document_id: str,
        chunks: Sequence[ChunkInput],
        vectors: Sequence[Sequence[float]],
        label: EmbeddingLabel,
    ) -> None:
        """Insert ``chunks`` with their embedding ``vectors`` and model label."""
        if len(chunks) != len(vectors):
            raise ValueError(f"{len(chunks)} chunks but {len(vectors)} vectors")
        async with self._db.client_tx(self._client_id) as conn:
            for chunk, vector in zip(chunks, vectors, strict=True):
                bbox_json = chunk.bbox.model_dump_json() if chunk.bbox else None
                await conn.execute(
                    """
                    INSERT INTO chunks
                        (chunk_id, client_id, document_id, page_number, bbox, text,
                         embedding, embedding_model, embedding_version, created_at)
                    VALUES ($1, $2, $3, $4, $5::jsonb, $6, $7::vector, $8, $9, now())
                    ON CONFLICT (chunk_id) DO UPDATE SET
                        text = EXCLUDED.text,
                        embedding = EXCLUDED.embedding,
                        embedding_model = EXCLUDED.embedding_model,
                        embedding_version = EXCLUDED.embedding_version
                    """,
                    chunk.chunk_id,
                    self._client_id,
                    document_id,
                    chunk.page_number,
                    bbox_json,
                    chunk.text,
                    vector_literal(vector),
                    label.model_name,
                    label.version,
                )

    async def search(
        self,
        query_vector: Sequence[float],
        *,
        document_type: str | None = None,
        vendor: str | None = None,
        since: date | None = None,
        until: date | None = None,
        limit: int = 5,
    ) -> tuple[ChunkMatch, ...]:
        """Return the most similar chunks for this client, applying filters first."""
        query = """
            SELECT c.chunk_id, c.document_id, c.page_number, c.bbox, c.text,
                   1 - (c.embedding <=> $1::vector) AS score
            FROM chunks c
            JOIN documents d ON d.document_id = c.document_id
            WHERE ($2::text IS NULL OR d.document_type = $2)
              AND ($3::text IS NULL OR d.vendor = $3)
              AND ($4::date IS NULL OR d.issue_date >= $4)
              AND ($5::date IS NULL OR d.issue_date <= $5)
            ORDER BY c.embedding <=> $1::vector
            LIMIT $6
        """
        async with self._db.client_tx(self._client_id) as conn:
            rows = await conn.fetch(
                query,
                vector_literal(query_vector),
                document_type,
                vendor,
                since,
                until,
                limit,
            )
        return tuple(_row_to_match(row) for row in rows)


def _row_to_match(row: asyncpg.Record) -> ChunkMatch:
    bbox = BoundingBox.model_validate_json(row["bbox"]) if row["bbox"] else None
    return ChunkMatch(
        chunk_id=row["chunk_id"],
        document_id=row["document_id"],
        page_number=row["page_number"],
        text=row["text"],
        score=float(row["score"]),
        bbox=bbox,
    )
