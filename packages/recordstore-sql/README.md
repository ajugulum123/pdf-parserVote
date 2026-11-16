# pdf-extract-recordstore-sql

In-memory and SQLite implementations of the core
[`RecordStore`](../core/src/pdf_extract_core/adapters/record.py) interface: durable
storage for `Document`s and their per-document `AuditRecord`s. Postgres (Supabase)
arrives in Phase 7; this package covers local and test use.

## What it does
- **`InMemoryRecordStore`** — dict-backed, zero setup; for tests and local runs.
- **`SqliteRecordStore`** — persistent, backed by SQLite via `aiosqlite`.

Both:
- store documents and audit records as Pydantic v2 JSON, so audit records **round-trip
  losslessly** (Decimal costs, timezone-aware datetimes and nested tuples restore exactly);
- upsert by document id;
- expose `query_field_decisions(*, document_id, client_id, field_name, path)` to query the
  audit trail by document, field and decision path;
- are fully `async` (all persistence is I/O).

The SQLite schema lives in versioned `migrations/*.sql`, applied in order on first use. It
mirrors the Phase 7 Supabase/Postgres layout — `client_id` on every table (ready for
row-level security), ISO-8601 timestamps and JSON payloads — so the Postgres schema can
mirror it directly.

## What it needs
- `pdf-extract-core` (the interface and domain types) and `aiosqlite` (pinned).
- `SqliteRecordStore` takes a database path, or reads it from the `PDF_EXTRACT_SQLITE_PATH`
  environment variable via `SqliteRecordStore.from_env()`. No secrets are read.

## Usage
```python
from pdf_extract_recordstore_sql import SqliteRecordStore

async with SqliteRecordStore.from_env() as store:
    await store.save_document(document)
    await store.save_audit_record(record)
    judged = await store.query_field_decisions(path=DecisionPath.JUDGE)
```

`InMemoryRecordStore()` is a drop-in replacement with the same methods.

## Tests
From the repo root: `uv run pytest packages/recordstore-sql`. Both adapters run the shared
`RecordStoreConformance` suite from `pdf_extract_core.testing`; no live network or secrets.
