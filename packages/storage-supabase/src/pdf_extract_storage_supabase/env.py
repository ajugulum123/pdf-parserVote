"""Environment-variable names and config loaders for the Supabase adapters.

Fixed names from the repo-root ``.env.example``. The service-role key and the database
URL are secrets, read from the environment and never hardcoded, stored on a model, or
logged. The app connects to Postgres with ``SUPABASE_DB_URL`` (asyncpg) and to Storage
with ``SUPABASE_URL`` + ``SUPABASE_SERVICE_ROLE_KEY``.
"""

import os
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

ENV_SUPABASE_URL = "SUPABASE_URL"
ENV_SERVICE_ROLE_KEY = "SUPABASE_SERVICE_ROLE_KEY"
ENV_DB_URL = "SUPABASE_DB_URL"
ENV_STORAGE_BUCKET = "PDF_EXTRACT_STORAGE_BUCKET"


class StorageConfig(BaseModel):
    """Supabase Storage connection config (secret key held only for request headers)."""

    model_config = ConfigDict(frozen=True)

    base_url: str = Field(min_length=1)
    service_role_key: str = Field(min_length=1, repr=False)
    bucket: str = Field(min_length=1)


def _require(env: Mapping[str, str], name: str) -> str:
    value = env.get(name)
    if not value:
        raise KeyError(f"missing required environment variable: {name}")
    return value


def load_storage_config(env: Mapping[str, str] | None = None) -> StorageConfig:
    """Build a :class:`StorageConfig` from the environment."""
    environ: Mapping[str, str] = env if env is not None else os.environ
    return StorageConfig(
        base_url=_require(environ, ENV_SUPABASE_URL),
        service_role_key=_require(environ, ENV_SERVICE_ROLE_KEY),
        bucket=_require(environ, ENV_STORAGE_BUCKET),
    )


def load_db_url(env: Mapping[str, str] | None = None) -> str:
    """Return the Postgres connection URL (``SUPABASE_DB_URL``); a secret, never logged."""
    environ: Mapping[str, str] = env if env is not None else os.environ
    return _require(environ, ENV_DB_URL)
