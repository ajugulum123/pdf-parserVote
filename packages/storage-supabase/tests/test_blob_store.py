"""SupabaseBlobStore tests over an httpx mock transport — no live HTTP.

The mock transport implements a tiny in-memory object store so the shared
``BlobStoreConformance`` suite runs against the real adapter, plus adapter-specific checks
for the Supabase REST request shapes and key safety.
"""

import asyncio

import httpx
import pytest

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.testing.conformance import BlobStoreConformance
from pdf_extract_storage_supabase import StorageConfig, SupabaseBlobStore, blob_key

BUCKET = "pdfs"
PREFIX = f"/storage/v1/object/{BUCKET}/"
INFO_PREFIX = f"/storage/v1/object/info/{BUCKET}/"


def make_transport(objects: dict[str, bytes]) -> httpx.MockTransport:
    """A mock transport backing an in-memory object store, tracking seen headers."""

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith(INFO_PREFIX):
            key = path[len(INFO_PREFIX) :]
            if key in objects:
                return httpx.Response(200, json={"name": key, "size": len(objects[key])})
            return httpx.Response(404, json={"error": "not found"})
        if path.startswith(PREFIX):
            key = path[len(PREFIX) :]
            if request.method == "POST":
                objects[key] = request.content
                return httpx.Response(200, json={"Key": f"{BUCKET}/{key}"})
            if request.method == "GET":
                if key in objects:
                    return httpx.Response(200, content=objects[key])
                return httpx.Response(404, json={"error": "not found"})
            if request.method == "DELETE":
                objects.pop(key, None)
                return httpx.Response(200, json={})
        return httpx.Response(400, json={"error": f"unexpected {request.method} {path}"})

    return httpx.MockTransport(handler)


def make_store(objects: dict[str, bytes] | None = None) -> SupabaseBlobStore:
    store_objects = objects if objects is not None else {}
    client = httpx.AsyncClient(
        transport=make_transport(store_objects), base_url="https://proj.supabase.co"
    )
    config = StorageConfig(
        base_url="https://proj.supabase.co", service_role_key="svc", bucket=BUCKET
    )
    return SupabaseBlobStore(config, client=client)


class TestSupabaseBlobStore(BlobStoreConformance):
    def make_blob_store(self) -> BlobStore:
        return make_store()


def test_blob_key_namespacing() -> None:
    assert blob_key("client-a", "sha256:abc", "original.pdf") == "client-a/sha256:abc/original.pdf"


def test_blob_key_rejects_traversal() -> None:
    with pytest.raises(ValueError, match="invalid key segment"):
        blob_key("client-a", "..", "x")


def test_sends_auth_headers_and_upsert() -> None:
    seen: dict[str, httpx.Headers] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen[request.method] = request.headers
        return httpx.Response(200, json={}, content=b"data" if request.method == "GET" else b"")

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://p.co")
    config = StorageConfig(base_url="https://p.co", service_role_key="secret-key", bucket=BUCKET)
    store = SupabaseBlobStore(config, client=client)

    async def check() -> None:
        await store.put("client-a/h/original.pdf", b"data", "application/pdf")

    asyncio.run(check())
    headers = seen["POST"]
    assert headers["authorization"] == "Bearer secret-key"
    assert headers["apikey"] == "secret-key"
    assert headers["content-type"] == "application/pdf"
    assert headers["x-upsert"] == "true"


def test_unsafe_key_rejected_before_request() -> None:
    store = make_store()

    async def check() -> None:
        with pytest.raises(ValueError, match="unsafe blob key"):
            await store.get("../etc/passwd")

    asyncio.run(check())
