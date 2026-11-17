"""PostgresRecordStore tests against a Docker pgvector Postgres (skipped without Docker).

Reuses the shared ``RecordStoreConformance`` suite from ``pdf_extract_core.testing`` so
the Postgres adapter is held to the same contract as the in-memory one, plus checks for
faithful audit round-trip, the metadata columns, and FK cascade on delete.
"""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.models.decision import DecisionPath
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.conformance import RecordStoreConformance
from pdf_extract_storage_supabase import (
    Database,
    ExtractedSummary,
    PostgresRecordStore,
    SourceEmail,
)

CLIENT = "client-acme"


class TestPostgresRecordStore(RecordStoreConformance):
    @pytest.fixture(autouse=True)
    def _bind_dsn(self, app_dsn: str) -> None:
        self._dsn = app_dsn

    def make_record_store(self) -> RecordStore:
        return PostgresRecordStore(Database.from_dsn(self._dsn), CLIENT)


def _store(dsn: str) -> PostgresRecordStore:
    return PostgresRecordStore(Database.from_dsn(dsn), CLIENT)


def test_audit_record_round_trips_faithfully(app_dsn: str) -> None:
    async def check() -> None:
        store = _store(app_dsn)
        record = samples.make_audit_record()
        await store.save_audit_record(record)
        fetched = await store.get_audit_record(record.document_id)
        assert fetched == record  # full structural equality, nested evidence included

    asyncio.run(check())


def test_save_audit_is_idempotent(app_dsn: str) -> None:
    async def check() -> None:
        store = _store(app_dsn)
        record = samples.make_audit_record()
        await store.save_audit_record(record)
        await store.save_audit_record(record)  # re-save must not duplicate child rows
        fetched = await store.get_audit_record(record.document_id)
        assert fetched is not None
        assert len(fetched.field_decisions) == len(record.field_decisions)
        assert len(fetched.field_decisions[0].votes) == len(record.field_decisions[0].votes)

    asyncio.run(check())


def test_wrong_client_rejected(app_dsn: str) -> None:
    async def check() -> None:
        store = PostgresRecordStore(Database.from_dsn(app_dsn), "someone-else")
        with pytest.raises(ValueError, match="does not match store client"):
            await store.save_document(samples.make_document())

    asyncio.run(check())


def test_set_metadata_and_delete_cascade(app_dsn: str) -> None:
    async def check() -> None:
        store = _store(app_dsn)
        document = samples.make_document()
        await store.save_document(document)
        await store.save_audit_record(samples.make_audit_record())
        await store.set_document_metadata(
            document.document_id,
            status="extracted",
            summary=ExtractedSummary(
                document_type="invoice",
                vendor="Acme",
                total_amount=Decimal("1250.00"),
                currency="USD",
            ),
            source_email=SourceEmail(sender="billing@acme.com", domain="acme.com", spf="pass"),
            processed_at=datetime(2026, 1, 17, tzinfo=UTC),
        )
        # Deleting the document cascades to its audit rows.
        await store.delete_document(document.document_id)
        assert await store.get_document(document.document_id) is None
        assert await store.get_audit_record(document.document_id) is None

    asyncio.run(check())


def test_field_decision_path_preserved(app_dsn: str) -> None:
    async def check() -> None:
        store = _store(app_dsn)
        record = samples.make_audit_record()
        await store.save_audit_record(record)
        fetched = await store.get_audit_record(record.document_id)
        assert fetched is not None
        assert fetched.field_decisions[0].path == DecisionPath.ACCEPTED
        assert fetched.field_decisions[0].judge is not None

    asyncio.run(check())
