"""Behavioural tests for both RecordStore adapters: upsert, lossless round-trip,
audit-trail querying, index maintenance, migrations and the env loader.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest

from pdf_extract_core.models.decision import DecisionPath
from pdf_extract_core.testing import samples
from pdf_extract_recordstore_sql import (
    ENV_SQLITE_PATH,
    InMemoryRecordStore,
    SqliteRecordStore,
)

# Any object exposing the RecordStore methods plus query_field_decisions.
Store = Any
StoreFactory = Callable[[], Store]

STORE_FACTORIES = [
    pytest.param(InMemoryRecordStore, id="memory"),
    pytest.param(lambda: SqliteRecordStore(":memory:"), id="sqlite"),
]


def run(body: Callable[[Store], Awaitable[None]], factory: StoreFactory) -> None:
    """Build a store, run ``body`` against it, then close it if it is closeable."""

    async def main() -> None:
        store = factory()
        try:
            await body(store)
        finally:
            closer = getattr(store, "close", None)
            if closer is not None:
                await closer()

    asyncio.run(main())


def _record_with_paths() -> Any:
    accepted = samples.make_field_decision()
    judged = accepted.model_copy(update={"field_name": "total", "path": DecisionPath.JUDGE})
    human = accepted.model_copy(update={"field_name": "notes", "path": DecisionPath.HUMAN})
    return samples.make_audit_record().model_copy(
        update={"field_decisions": (accepted, judged, human)}
    )


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_document_upsert(factory: StoreFactory) -> None:
    async def body(store: Store) -> None:
        document = samples.make_document()
        await store.save_document(document)
        await store.save_document(document.model_copy(update={"client_id": "client-new"}))
        fetched = await store.get_document(document.document_id)
        assert fetched is not None
        assert fetched.client_id == "client-new"

    run(body, factory)


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_audit_record_lossless_roundtrip(factory: StoreFactory) -> None:
    async def body(store: Store) -> None:
        record = samples.make_audit_record()
        await store.save_audit_record(record)
        fetched = await store.get_audit_record(record.document_id)
        # Deep equality covers Decimal costs, tz-aware datetimes and nested tuples.
        assert fetched == record

    run(body, factory)


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_missing_lookups_return_none(factory: StoreFactory) -> None:
    async def body(store: Store) -> None:
        assert await store.get_document("sha256:absent") is None
        assert await store.get_audit_record("sha256:absent") is None
        assert await store.query_field_decisions(document_id="sha256:absent") == []

    run(body, factory)


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_query_by_field_and_path(factory: StoreFactory) -> None:
    async def body(store: Store) -> None:
        record = _record_with_paths()
        await store.save_audit_record(record)

        by_field = await store.query_field_decisions(field_name="total")
        assert [d.field_name for d in by_field] == ["total"]
        assert by_field[0].path is DecisionPath.JUDGE

        by_path = await store.query_field_decisions(path=DecisionPath.HUMAN)
        assert [d.field_name for d in by_path] == ["notes"]

        by_doc = await store.query_field_decisions(document_id=record.document_id)
        assert len(by_doc) == 3

        by_client = await store.query_field_decisions(client_id="client-acme")
        assert len(by_client) == 3
        assert await store.query_field_decisions(client_id="nobody") == []

    run(body, factory)


@pytest.mark.parametrize("factory", STORE_FACTORIES)
def test_resave_replaces_index(factory: StoreFactory) -> None:
    async def body(store: Store) -> None:
        record = _record_with_paths()
        await store.save_audit_record(record)
        assert len(await store.query_field_decisions(document_id=record.document_id)) == 3

        trimmed = record.model_copy(update={"field_decisions": (samples.make_field_decision(),)})
        await store.save_audit_record(trimmed)
        remaining = await store.query_field_decisions(document_id=record.document_id)
        assert [d.field_name for d in remaining] == ["invoice_number"]

    run(body, factory)


def test_sqlite_persists_across_reopen(tmp_path: Path) -> None:
    db_path = str(tmp_path / "records.db")

    async def write() -> None:
        store = SqliteRecordStore(db_path)
        await store.save_document(samples.make_document())
        await store.save_audit_record(_record_with_paths())
        await store.close()

    async def read() -> None:
        store = SqliteRecordStore(db_path)
        try:
            fetched = await store.get_document(samples.sample_document_id())
            assert fetched is not None
            assert len(await store.query_field_decisions(path=DecisionPath.JUDGE)) == 1
        finally:
            await store.close()

    asyncio.run(write())
    asyncio.run(read())


def test_sqlite_context_manager(tmp_path: Path) -> None:
    db_path = str(tmp_path / "ctx.db")

    async def body() -> None:
        async with SqliteRecordStore(db_path) as store:
            await store.save_document(samples.make_document())
            assert await store.get_document(samples.sample_document_id()) is not None

    asyncio.run(body())


def test_from_env_reads_path(tmp_path: Path) -> None:
    db_path = str(tmp_path / "env.db")

    async def body() -> None:
        store = SqliteRecordStore.from_env({ENV_SQLITE_PATH: db_path})
        try:
            await store.save_document(samples.make_document())
            assert await store.get_document(samples.sample_document_id()) is not None
        finally:
            await store.close()

    asyncio.run(body())


def test_from_env_missing_raises() -> None:
    with pytest.raises(KeyError):
        SqliteRecordStore.from_env({})
