"""Supabase Storage :class:`~pdf_extract_core.adapters.blob.BlobStore`.

Stores opaque bytes (original PDFs, rendered page images, OCR JSON) as objects in a
Supabase Storage bucket over the REST API. Keys are ``/``-separated object paths;
:func:`blob_key` builds ``<client>/<content_hash>/<name>`` so originals dedupe by content
hash and every object sits under a per-client prefix (the storage half of client
isolation; bucket RLS policies enforce it server-side).

All I/O is async over an injected :class:`httpx.AsyncClient`, so tests drive it with a
mock transport and no live HTTP. The service-role key is sent only as request headers and
is never logged.
"""

import httpx

from pdf_extract_storage_supabase.env import StorageConfig, load_storage_config

_FORBIDDEN_SEGMENTS = {"", ".", ".."}

_OBJECT_PATH = "/storage/v1/object"


def blob_key(client: str, content_hash: str, name: str) -> str:
    """Build a namespaced object key ``<client>/<content_hash>/<name>``.

    Each part must be a single safe path segment (no separators or traversal).
    """
    for part in (client, content_hash, name):
        if part in _FORBIDDEN_SEGMENTS or "/" in part or "\\" in part or "\x00" in part:
            raise ValueError(f"invalid key segment: {part!r}")
    return f"{client}/{content_hash}/{name}"


def _check_key(key: str) -> None:
    if not key or key.startswith("/") or "\\" in key or "\x00" in key:
        raise ValueError(f"unsafe blob key: {key!r}")
    for part in key.split("/"):
        if part in _FORBIDDEN_SEGMENTS:
            raise ValueError(f"unsafe blob key: {key!r}")


class SupabaseBlobStore:
    """Byte storage backed by a Supabase Storage bucket."""

    def __init__(
        self,
        config: StorageConfig | None = None,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config if config is not None else load_storage_config()
        self._client = (
            client if client is not None else httpx.AsyncClient(base_url=self._config.base_url)
        )

    def _headers(self) -> dict[str, str]:
        key = self._config.service_role_key
        return {"Authorization": f"Bearer {key}", "apikey": key}

    def _object_url(self, key: str) -> str:
        return f"{_OBJECT_PATH}/{self._config.bucket}/{key}"

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        """Upload ``data`` under ``key`` (upsert) and return the key."""
        _check_key(key)
        headers = self._headers()
        headers["Content-Type"] = content_type
        headers["x-upsert"] = "true"
        response = await self._client.post(self._object_url(key), content=data, headers=headers)
        response.raise_for_status()
        return key

    async def get(self, key: str) -> bytes:
        """Download the bytes under ``key``; raise ``KeyError`` if absent."""
        _check_key(key)
        response = await self._client.get(self._object_url(key), headers=self._headers())
        if response.status_code == httpx.codes.NOT_FOUND:
            raise KeyError(key)
        response.raise_for_status()
        return response.content

    async def exists(self, key: str) -> bool:
        """Return whether ``key`` has a stored object (via the object info endpoint)."""
        _check_key(key)
        url = f"{_OBJECT_PATH}/info/{self._config.bucket}/{key}"
        response = await self._client.get(url, headers=self._headers())
        if response.status_code == httpx.codes.NOT_FOUND:
            return False
        response.raise_for_status()
        return True

    async def delete(self, key: str) -> None:
        """Delete the object under ``key`` (no error if already absent)."""
        _check_key(key)
        response = await self._client.delete(self._object_url(key), headers=self._headers())
        if response.status_code == httpx.codes.NOT_FOUND:
            return
        response.raise_for_status()

    async def aclose(self) -> None:
        await self._client.aclose()
