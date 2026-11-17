"""Async Postgres access with per-session client binding for row-level security.

Every client-data table has RLS policies keyed on ``current_setting('app.current_client_id')``.
The app binds one client per logical session: :meth:`Database.client_tx` opens a
transaction and sets that GUC *locally* (so it is scoped to the transaction) before
yielding the connection. Running under a non-superuser app role, this makes RLS the real
gate — a query can only ever touch the bound client's rows.

Two backends share one interface: a pooled :meth:`Database.connect` for production, and a
connect-per-call :meth:`Database.from_dsn` that opens and closes a connection per
transaction. The latter keeps no resource alive beyond the call, which suits tests that
create a store inside a short-lived event loop. asyncpg is the single pinned driver this
module imports.
"""

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

import asyncpg


class Database:
    """Client-scoped Postgres access, pooled or connect-per-call."""

    def __init__(self, pool: asyncpg.Pool | None = None, *, dsn: str | None = None) -> None:
        if (pool is None) == (dsn is None):
            raise ValueError("provide exactly one of pool or dsn")
        self._pool = pool
        self._dsn = dsn

    @classmethod
    async def connect(cls, dsn: str, *, min_size: int = 1, max_size: int = 5) -> "Database":
        """Create a pooled Database for ``dsn`` (production path)."""
        pool: asyncpg.Pool = await asyncpg.create_pool(
            dsn=dsn, min_size=min_size, max_size=max_size
        )
        return cls(pool)

    @classmethod
    def from_dsn(cls, dsn: str) -> "Database":
        """Create a connect-per-call Database for ``dsn`` (no pooling)."""
        return cls(dsn=dsn)

    async def close(self) -> None:
        if self._pool is not None:
            await self._pool.close()

    @asynccontextmanager
    async def client_tx(self, client_id: str) -> AsyncIterator[asyncpg.Connection]:
        """Yield a connection inside a transaction bound to ``client_id`` for RLS.

        ``set_config(..., is_local => true)`` scopes the client id to this transaction,
        so a pooled connection never leaks one client's binding into another's work.
        """
        if self._pool is not None:
            async with self._pool.acquire() as conn, conn.transaction():
                await self._bind(conn, client_id)
                yield conn
        else:
            assert self._dsn is not None
            conn = await asyncpg.connect(dsn=self._dsn)
            try:
                async with conn.transaction():
                    await self._bind(conn, client_id)
                    yield conn
            finally:
                await conn.close()

    @staticmethod
    async def _bind(conn: asyncpg.Connection, client_id: str) -> None:
        await conn.execute("SELECT set_config('app.current_client_id', $1, true)", client_id)

    async def fetch(self, client_id: str, query: str, *args: Any) -> Sequence[asyncpg.Record]:
        """Run a read in a client-bound transaction and return the rows."""
        async with self.client_tx(client_id) as conn:
            rows: list[asyncpg.Record] = await conn.fetch(query, *args)
            return rows

    async def execute(self, client_id: str, query: str, *args: Any) -> None:
        """Run a write in a client-bound transaction."""
        async with self.client_tx(client_id) as conn:
            await conn.execute(query, *args)
