"""Versioned SQL migration runner.

Applies the plain ``.sql`` files in :data:`MIGRATIONS_DIR` in filename order, once each,
tracking applied versions in a ``schema_migrations`` table. The files are ordinary SQL
the Supabase CLI could apply instead; this runner is the convenience path for local
Postgres and tests. Migrations create extensions and roles, so run them as a superuser
connection — never the RLS-bound app role.
"""

from pathlib import Path

import asyncpg

MIGRATIONS_DIR = Path(__file__).parent / "migrations"

_TRACKING_TABLE = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
)
"""


def migration_files(migrations_dir: Path = MIGRATIONS_DIR) -> list[Path]:
    """Return the migration ``.sql`` files in ascending version order."""
    return sorted(migrations_dir.glob("*.sql"))


async def apply_migrations(dsn: str, *, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply any not-yet-applied migrations and return the versions applied this run."""
    conn: asyncpg.Connection = await asyncpg.connect(dsn=dsn)
    try:
        await conn.execute(_TRACKING_TABLE)
        applied_rows = await conn.fetch("SELECT version FROM schema_migrations")
        already: set[str] = {row["version"] for row in applied_rows}
        newly_applied: list[str] = []
        for path in migration_files(migrations_dir):
            version = path.stem
            if version in already:
                continue
            sql = path.read_text(encoding="utf-8")
            async with conn.transaction():
                await conn.execute(sql)
                await conn.execute("INSERT INTO schema_migrations (version) VALUES ($1)", version)
            newly_applied.append(version)
        return newly_applied
    finally:
        await conn.close()
