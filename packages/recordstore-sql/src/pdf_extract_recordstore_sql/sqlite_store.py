"""A SQLite :class:`~pdf_extract_core.adapters.record.RecordStore` (aiosqlite).

The schema lives in versioned ``migrations/*.sql`` files, applied in order at startup
(lazily, on the first async call, so construction stays synchronous for the conformance
factory). The layout mirrors the Phase 7 Supabase/Postgres schema: client_id on every
table, ISO-8601 timestamps, lossless JSON payloads, and a queryable field-decision index.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from importlib import resources
from pathlib import PurePosixPath
from types import TracebackType

import aiosqlite

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import DecisionPath, FieldDecision
from pdf_extract_core.models.document import Document
from pdf_extract_recordstore_sql import _serde

ENV_SQLITE_PATH = "PDF_EXTRACT_SQLITE_PATH"
_MIGRATIONS_PACKAGE = "pdf_extract_recordstore_sql.migrations"


def _migration_scripts() -> list[tuple[int, str]]:
    """Return ``(version, sql)`` for every bundled migration, ordered by version."""
    scripts: list[tuple[int, str]] = []
    for entry in resources.files(_MIGRATIONS_PACKAGE).iterdir():
        name = PurePosixPath(entry.name).name
        if not name.endswith(".sql"):
            continue
        version = int(name.split("_", 1)[0])
        scripts.append((version, entry.read_text(encoding="utf-8")))
    scripts.sort(key=lambda item: item[0])
    return scripts


class SqliteRecordStore:
    """A :class:`RecordStore` backed by a SQLite database via aiosqlite."""

    def __init__(self, path: str = ":memory:") -> None:
        self._path = path
        self._conn: aiosqlite.Connection | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> SqliteRecordStore:
        """Build a store whose database path comes from ``PDF_EXTRACT_SQLITE_PATH``."""
        environ: Mapping[str, str] = env if env is not None else os.environ
        path = environ.get(ENV_SQLITE_PATH)
        if not path:
            raise KeyError(f"missing required environment variable: {ENV_SQLITE_PATH}")
        return cls(path)

    async def _ensure(self) -> aiosqlite.Connection:
        """Open the connection and apply migrations on first use."""
        if self._conn is None:
            # aiosqlite runs each connection on its own thread; mark it a daemon before
            # it starts so a store that is never explicitly closed (e.g. the shared
            # conformance factory) cannot keep the interpreter alive at exit.
            connection = aiosqlite.connect(self._path)
            connection.daemon = True
            self._conn = await connection
            await self._conn.execute("PRAGMA foreign_keys = ON")
            await self._migrate(self._conn)
        return self._conn

    @staticmethod
    async def _migrate(conn: aiosqlite.Connection) -> None:
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        async with conn.execute("SELECT version FROM schema_migrations") as cursor:
            applied = {row[0] for row in await cursor.fetchall()}
        for version, sql in _migration_scripts():
            if version in applied:
                continue
            await conn.executescript(sql)
            await conn.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, datetime('now'))",
                (version,),
            )
        await conn.commit()

    async def save_document(self, document: Document) -> None:
        conn = await self._ensure()
        await conn.execute(
            "INSERT OR REPLACE INTO documents (document_id, client_id, created_at, document) "
            "VALUES (?, ?, ?, ?)",
            (
                document.document_id,
                document.client_id,
                document.created_at.isoformat(),
                _serde.dump_document(document),
            ),
        )
        await conn.commit()

    async def get_document(self, document_id: str) -> Document | None:
        conn = await self._ensure()
        async with conn.execute(
            "SELECT document FROM documents WHERE document_id = ?", (document_id,)
        ) as cursor:
            row = await cursor.fetchone()
        return _serde.load_document(row[0]) if row is not None else None

    async def save_audit_record(self, record: AuditRecord) -> None:
        conn = await self._ensure()
        await conn.execute(
            "INSERT OR REPLACE INTO audit_records "
            "(document_id, client_id, started_at, finished_at, record) VALUES (?, ?, ?, ?, ?)",
            (
                record.document_id,
                record.client_id,
                record.started_at.isoformat(),
                record.finished_at.isoformat(),
                _serde.dump_audit_record(record),
            ),
        )
        await conn.execute(
            "DELETE FROM field_decisions WHERE document_id = ?", (record.document_id,)
        )
        await conn.executemany(
            "INSERT INTO field_decisions "
            "(document_id, client_id, field_name, decision_path, final_value, decision) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    r.document_id,
                    r.client_id,
                    r.field_name,
                    r.decision_path,
                    r.final_value,
                    r.decision_json,
                )
                for r in _serde.index_rows(record)
            ],
        )
        await conn.commit()

    async def get_audit_record(self, document_id: str) -> AuditRecord | None:
        conn = await self._ensure()
        async with conn.execute(
            "SELECT record FROM audit_records WHERE document_id = ?", (document_id,)
        ) as cursor:
            row = await cursor.fetchone()
        return _serde.load_audit_record(row[0]) if row is not None else None

    async def query_field_decisions(
        self,
        *,
        document_id: str | None = None,
        client_id: str | None = None,
        field_name: str | None = None,
        path: DecisionPath | None = None,
    ) -> list[FieldDecision]:
        """Return stored field decisions matching every supplied filter."""
        clauses: list[str] = []
        params: list[str] = []
        for column, value in (
            ("document_id", document_id),
            ("client_id", client_id),
            ("field_name", field_name),
            ("decision_path", path.value if path is not None else None),
        ):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        conn = await self._ensure()
        async with conn.execute(
            f"SELECT decision FROM field_decisions{where} ORDER BY field_name", params
        ) as cursor:
            rows = await cursor.fetchall()
        return [_serde.load_field_decision(row[0]) for row in rows]

    async def close(self) -> None:
        """Close the underlying connection, if one is open."""
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def __aenter__(self) -> SqliteRecordStore:
        await self._ensure()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()
