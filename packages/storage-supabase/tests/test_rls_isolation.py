"""Row-level-security isolation tests, run as the non-superuser app role.

Proves that a store bound to one client can never read or write another client's rows,
and that the app role itself is non-superuser and non-BYPASSRLS so the policies are really
in force (not silently skipped by a privileged connection).
"""

import asyncio
from datetime import UTC, datetime

import asyncpg
import pytest

from pdf_extract_core.models.document import Document, Page
from pdf_extract_storage_supabase import Database, PostgresRecordStore


def _document(document_id: str, client_id: str) -> Document:
    page = Page(page_number=1, image_width=100, image_height=100, dpi=72, text_layer="body")
    return Document(
        document_id=document_id,
        client_id=client_id,
        pages=(page,),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_app_role_is_not_privileged(app_dsn: str) -> None:
    async def check() -> None:
        conn = await asyncpg.connect(dsn=app_dsn)
        try:
            row = await conn.fetchrow(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
            )
        finally:
            await conn.close()
        assert row is not None
        assert row["rolsuper"] is False
        assert row["rolbypassrls"] is False

    asyncio.run(check())


def test_one_client_cannot_read_anothers_document(app_dsn: str) -> None:
    async def check() -> None:
        store_a = PostgresRecordStore(Database.from_dsn(app_dsn), "client-a")
        store_b = PostgresRecordStore(Database.from_dsn(app_dsn), "client-b")
        await store_a.save_document(_document("sha256:a", "client-a"))
        await store_b.save_document(_document("sha256:b", "client-b"))

        # Each client sees only its own document.
        assert (await store_a.get_document("sha256:a")) is not None
        assert (await store_a.get_document("sha256:b")) is None
        assert (await store_b.get_document("sha256:b")) is not None
        assert (await store_b.get_document("sha256:a")) is None

    asyncio.run(check())


def test_with_check_blocks_cross_client_insert(app_dsn: str) -> None:
    async def check() -> None:
        db = Database.from_dsn(app_dsn)
        # Bound to client-a, try to insert a row stamped client-b: the WITH CHECK fails.
        with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
            async with db.client_tx("client-a") as conn:
                await conn.execute(
                    "INSERT INTO documents (document_id, client_id, created_at) "
                    "VALUES ($1, $2, $3)",
                    "sha256:sneaky",
                    "client-b",
                    datetime(2026, 1, 1, tzinfo=UTC),
                )

    asyncio.run(check())


def test_unbound_session_sees_nothing(app_dsn: str) -> None:
    async def check() -> None:
        store_a = PostgresRecordStore(Database.from_dsn(app_dsn), "client-a")
        await store_a.save_document(_document("sha256:a", "client-a"))

        # A raw connection with no app.current_client_id set sees zero rows.
        conn = await asyncpg.connect(dsn=app_dsn)
        try:
            count = await conn.fetchval("SELECT count(*) FROM documents")
        finally:
            await conn.close()
        assert count == 0

    asyncio.run(check())
