import asyncio

from pdf_extract_core.models.document import document_id
from pdf_extract_core.testing.fakes import FakeBlobStore, FakeRecordStore
from pdf_extract_ingest_gmail.handoff import handoff_pdf, original_pdf_key

PDF = b"%PDF-1.4 invoice bytes"


def test_original_pdf_key_strips_hash_prefix() -> None:
    doc_id = document_id(PDF)
    key = original_pdf_key("acme", doc_id)
    assert key == f"acme/{doc_id.split(':', 1)[1]}/original.pdf"
    assert ":" not in key


def test_handoff_stores_blob_and_creates_document() -> None:
    async def scenario() -> None:
        blob, record = FakeBlobStore(), FakeRecordStore()
        document = await handoff_pdf(PDF, "acme", blob=blob, record=record)

        assert document.document_id == document_id(PDF)
        assert document.client_id == "acme"
        assert document.pages == ()
        assert document.pdf_key == original_pdf_key("acme", document.document_id)

        assert await blob.get(document.pdf_key) == PDF
        stored = await record.get_document(document.document_id)
        assert stored is not None
        assert stored.pdf_key == document.pdf_key

    asyncio.run(scenario())


def test_handoff_is_idempotent_by_content_hash() -> None:
    async def scenario() -> None:
        blob, record = FakeBlobStore(), FakeRecordStore()
        first = await handoff_pdf(PDF, "acme", blob=blob, record=record)
        second = await handoff_pdf(PDF, "acme", blob=blob, record=record)
        assert first.document_id == second.document_id
        assert first.pdf_key == second.pdf_key

    asyncio.run(scenario())
