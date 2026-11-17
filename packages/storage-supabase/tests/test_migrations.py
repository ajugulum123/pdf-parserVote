"""Migration runner tests against Docker pgvector: idempotency and resulting schema."""

import asyncio

import asyncpg

from pdf_extract_storage_supabase import apply_migrations, migration_files


def test_migration_files_sorted() -> None:
    names = [p.stem for p in migration_files()]
    assert names == sorted(names)
    assert "0001_init" in names
    assert "0002_app_role" in names


def test_reapply_is_idempotent(superuser_dsn: str) -> None:
    async def check() -> None:
        # The session fixture already applied them, so a re-run applies nothing new.
        applied = await apply_migrations(superuser_dsn)
        assert applied == []
        conn = await asyncpg.connect(dsn=superuser_dsn)
        try:
            count = await conn.fetchval("SELECT count(*) FROM schema_migrations")
        finally:
            await conn.close()
        assert count == len(migration_files())

    asyncio.run(check())


def test_schema_has_pgvector_and_hnsw(superuser_dsn: str) -> None:
    async def check() -> None:
        conn = await asyncpg.connect(dsn=superuser_dsn)
        try:
            has_vector = await conn.fetchval(
                "SELECT count(*) FROM pg_extension WHERE extname = 'vector'"
            )
            has_index = await conn.fetchval(
                "SELECT count(*) FROM pg_indexes WHERE indexname = 'chunks_embedding_hnsw'"
            )
            rls_tables = await conn.fetchval(
                "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND rowsecurity = true"
            )
        finally:
            await conn.close()
        assert has_vector == 1
        assert has_index == 1
        assert rls_tables == 9  # every client-data table has RLS enabled

    asyncio.run(check())
