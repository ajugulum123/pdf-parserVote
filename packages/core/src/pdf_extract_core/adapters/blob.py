"""The blob store adapter interface.

Stores and retrieves opaque bytes by key: original PDFs, rendered page images and OCR
JSON. A local-filesystem adapter ships first; GCS arrives in Phase 7. All methods are
async because storage is I/O.
"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class BlobStore(Protocol):
    """Content-addressed-friendly byte storage keyed by string."""

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        """Store ``data`` under ``key`` and return the key (or a URI for it)."""
        ...

    async def get(self, key: str) -> bytes:
        """Return the bytes stored under ``key``; raise ``KeyError`` if absent."""
        ...

    async def exists(self, key: str) -> bool:
        """Return whether ``key`` has stored bytes."""
        ...
