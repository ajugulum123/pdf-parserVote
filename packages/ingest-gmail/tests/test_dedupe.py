import asyncio
from datetime import UTC, datetime

from pdf_extract_core.models.document import Document, document_id
from pdf_extract_core.testing.fakes import FakeRecordStore
from pdf_extract_ingest_gmail.dedupe import Deduplicator, InMemoryProcessedLog, ProcessedLog


def test_in_memory_log_marks_and_reports() -> None:
    async def scenario() -> None:
        log = InMemoryProcessedLog()
        assert await log.was_processed("m1") is False
        await log.mark_processed("m1")
        assert await log.was_processed("m1") is True
        assert await log.was_processed("m2") is False

    asyncio.run(scenario())


def test_in_memory_log_satisfies_protocol() -> None:
    assert isinstance(InMemoryProcessedLog(), ProcessedLog)


def test_deduplicator_message_seen() -> None:
    async def scenario() -> None:
        dedup = Deduplicator(InMemoryProcessedLog(), FakeRecordStore())
        assert await dedup.message_seen("mid") is False
        await dedup.mark_message("mid")
        assert await dedup.message_seen("mid") is True

    asyncio.run(scenario())


def test_deduplicator_document_seen_via_record_store() -> None:
    async def scenario() -> None:
        record = FakeRecordStore()
        dedup = Deduplicator(InMemoryProcessedLog(), record)
        doc_id = document_id(b"%PDF bytes")
        assert await dedup.document_seen(doc_id) is False
        await record.save_document(
            Document(
                document_id=doc_id,
                client_id="acme",
                pages=(),
                created_at=datetime.now(UTC),
            )
        )
        assert await dedup.document_seen(doc_id) is True

    asyncio.run(scenario())
