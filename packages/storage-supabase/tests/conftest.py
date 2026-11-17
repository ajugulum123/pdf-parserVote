"""Docker-backed Postgres fixtures for the Supabase storage tests.

A session-scoped ``pgvector/pgvector:pg16`` container is started with trust auth on an
ephemeral port, the migrations are applied as superuser, and two DSNs are exposed: a
superuser DSN (setup/teardown only) and the non-superuser ``pdf_extract_app`` DSN the
store and retrieval tests use, so row-level security is really enforced.

Everything is skipped cleanly when Docker is unavailable or a container cannot start, so
the suite still runs (minus these tests) on a machine without Docker.
"""

import asyncio
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator

import asyncpg
import pytest

from pdf_extract_storage_supabase import apply_migrations

PGVECTOR_IMAGE = "pgvector/pgvector:pg16"
_CONTAINER_PORT = "5432/tcp"


def _docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    result = subprocess.run(["docker", "info"], capture_output=True, text=True, check=False)
    return result.returncode == 0


def _start_container() -> tuple[str, int]:
    """Start the pgvector container; return (container_id, host_port)."""
    name = f"pdf-extract-pg-{uuid.uuid4().hex[:8]}"
    run = subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            name,
            "-e",
            "POSTGRES_HOST_AUTH_METHOD=trust",
            "-p",
            "127.0.0.1:0:5432",
            PGVECTOR_IMAGE,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    container_id = run.stdout.strip()
    port_out = subprocess.run(
        ["docker", "port", container_id, _CONTAINER_PORT],
        capture_output=True,
        text=True,
        check=True,
    )
    # e.g. "127.0.0.1:49162"
    host_port = int(port_out.stdout.strip().split(":")[-1])
    return container_id, host_port


def _stop_container(container_id: str) -> None:
    subprocess.run(["docker", "rm", "-f", container_id], capture_output=True, check=False)


async def _wait_ready(dsn: str, *, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            conn = await asyncpg.connect(dsn=dsn)
            await conn.execute("SELECT 1")
            await conn.close()
            return
        except Exception as exc:
            last_exc = exc
            await asyncio.sleep(0.5)
    raise TimeoutError(f"postgres not ready within {timeout}s: {last_exc}")


@pytest.fixture(scope="session")
def pg_dsns() -> Iterator[tuple[str, str]]:
    """Yield (superuser_dsn, app_dsn) for a migrated pgvector container, or skip."""
    if not _docker_available():
        pytest.skip("Docker is not available; skipping Postgres-backed tests")
    try:
        container_id, port = _start_container()
    except (subprocess.CalledProcessError, OSError) as exc:  # pragma: no cover - env-specific
        pytest.skip(f"could not start pgvector container: {exc}")

    superuser_dsn = f"postgresql://postgres@127.0.0.1:{port}/postgres"
    app_dsn = f"postgresql://pdf_extract_app@127.0.0.1:{port}/postgres"
    try:
        asyncio.run(_wait_ready(superuser_dsn))
        asyncio.run(apply_migrations(superuser_dsn))
        yield superuser_dsn, app_dsn
    finally:
        _stop_container(container_id)


@pytest.fixture
def superuser_dsn(pg_dsns: tuple[str, str]) -> str:
    return pg_dsns[0]


@pytest.fixture
def app_dsn(pg_dsns: tuple[str, str]) -> str:
    return pg_dsns[1]


@pytest.fixture(autouse=True)
def _clean_db(request: pytest.FixtureRequest) -> None:
    """Truncate all data tables before each Postgres-backed test."""
    if "pg_dsns" not in request.fixturenames and not _uses_pg(request):
        return
    dsn = request.getfixturevalue("pg_dsns")[0]

    async def truncate() -> None:
        conn = await asyncpg.connect(dsn=dsn)
        try:
            await conn.execute("TRUNCATE documents RESTART IDENTITY CASCADE")
        finally:
            await conn.close()

    asyncio.run(truncate())


def _uses_pg(request: pytest.FixtureRequest) -> bool:
    names = set(request.fixturenames)
    return bool(names & {"app_dsn", "superuser_dsn", "pg_dsns"})
