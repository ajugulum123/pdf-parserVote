"""Retrieval router tests against Docker pgvector: structured, unstructured, mixed, isolation.

A deterministic fake embedder maps text to a sparse 768-dim vector (the migration's column
width), so chunks and queries that share words score higher — no live embedding call.
"""

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal

from pdf_extract_core.models.document import Document, Page
from pdf_extract_storage_supabase import (
    ChunkInput,
    ChunkStore,
    Database,
    EmbeddingLabel,
    ExtractedSummary,
    PostgresRecordStore,
    QuestionKind,
    RetrievalRouter,
)

DIM = 768
LABEL = EmbeddingLabel(model_name="fake-embed", version="v1")


def _vec(text: str) -> list[float]:
    """A sparse, deterministic pseudo-embedding: shared tokens overlap dimensions."""
    vector = [0.0] * DIM
    for token in text.lower().split():
        vector[hash(token) % DIM] += 1.0
    if not any(vector):
        vector[0] = 1.0
    return vector


class FakeEmbedder:
    async def embed_query(self, text: str) -> list[float]:
        return _vec(text)


def _document(document_id: str, client_id: str) -> Document:
    page = Page(page_number=1, image_width=100, image_height=100, dpi=72, text_layer="body")
    return Document(
        document_id=document_id,
        client_id=client_id,
        pages=(page,),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


async def _seed_client(dsn: str, client_id: str, vendor: str, texts: dict[str, str]) -> None:
    """Create one document for a client with metadata and chunks keyed by id -> text."""
    store = PostgresRecordStore(Database.from_dsn(dsn), client_id)
    doc_id = f"sha256:{client_id}"
    await store.save_document(_document(doc_id, client_id))
    await store.set_document_metadata(
        doc_id,
        status="extracted",
        summary=ExtractedSummary(
            document_type="invoice",
            vendor=vendor,
            issue_date=date(2026, 3, 15),
            total_amount=Decimal("1000.00"),
            currency="USD",
        ),
    )
    chunks = ChunkStore(Database.from_dsn(dsn), client_id)
    inputs = [
        ChunkInput(chunk_id=f"{doc_id}:{cid}", page_number=1, text=text)
        for cid, text in texts.items()
    ]
    vectors = [_vec(c.text) for c in inputs]
    await chunks.add_chunks(doc_id, inputs, vectors, LABEL)


def test_structured_question_returns_client_rows(app_dsn: str) -> None:
    async def check() -> None:
        await _seed_client(app_dsn, "client-a", "Acme", {"c1": "late payment terms"})
        await _seed_client(app_dsn, "client-b", "Globex", {"c1": "warranty clause"})
        router = RetrievalRouter(Database.from_dsn(app_dsn), "client-a", FakeEmbedder())
        answer = await router.answer("How much did Acme invoice in Q1?")
        assert answer.kind == QuestionKind.STRUCTURED
        assert len(answer.rows) == 1
        assert answer.rows[0].vendor == "Acme"
        assert answer.matches == ()

    asyncio.run(check())


def test_unstructured_question_returns_citations(app_dsn: str) -> None:
    async def check() -> None:
        await _seed_client(
            app_dsn,
            "client-a",
            "Acme",
            {"c1": "late payment penalty terms", "c2": "delivery schedule details"},
        )
        router = RetrievalRouter(Database.from_dsn(app_dsn), "client-a", FakeEmbedder())
        answer = await router.answer("What do the late payment terms say?")
        assert answer.kind == QuestionKind.UNSTRUCTURED
        assert answer.rows == ()
        assert len(answer.matches) >= 1
        top = answer.matches[0]
        assert top.text == "late payment penalty terms"
        assert top.page_number == 1
        assert top.document_id == "sha256:client-a"

    asyncio.run(check())


def test_mixed_question_uses_both_paths(app_dsn: str) -> None:
    async def check() -> None:
        await _seed_client(app_dsn, "client-a", "Acme", {"c1": "late payment penalty terms"})
        router = RetrievalRouter(Database.from_dsn(app_dsn), "client-a", FakeEmbedder())
        answer = await router.answer(
            "How much did Acme invoice, and what do the payment terms say?"
        )
        assert answer.kind == QuestionKind.MIXED
        assert len(answer.rows) == 1
        assert len(answer.matches) >= 1

    asyncio.run(check())


def test_retrieval_never_crosses_clients(app_dsn: str) -> None:
    async def check() -> None:
        await _seed_client(app_dsn, "client-a", "Acme", {"c1": "acme confidential terms"})
        await _seed_client(app_dsn, "client-b", "Globex", {"c1": "acme confidential terms"})
        # Client B asks a RAG question whose text exactly matches client A's chunk.
        router_b = RetrievalRouter(Database.from_dsn(app_dsn), "client-b", FakeEmbedder())
        answer = await router_b.answer("What are the acme confidential terms?")
        assert all(m.document_id == "sha256:client-b" for m in answer.matches)
        # And the structured path for B never returns A's vendor.
        rows = await router_b.answer("How much in total?")
        assert all(r.document_id == "sha256:client-b" for r in rows.rows)

    asyncio.run(check())


def test_vendor_filter_applies(app_dsn: str) -> None:
    async def check() -> None:
        await _seed_client(app_dsn, "client-a", "Acme", {"c1": "terms"})
        router = RetrievalRouter(Database.from_dsn(app_dsn), "client-a", FakeEmbedder())
        answer = await router.answer("How many invoices?", vendor="Globex")
        assert answer.rows == ()  # no Acme rows match a Globex filter

    asyncio.run(check())
