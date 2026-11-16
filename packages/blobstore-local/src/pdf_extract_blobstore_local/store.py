"""Local-filesystem :class:`~pdf_extract_core.adapters.blob.BlobStore`.

Stores opaque bytes (original PDFs, rendered page images, OCR JSON) under a root
directory. Keys are ``/``-separated relative paths; a dedicated namespacing helper,
:func:`blob_key`, builds ``<client>/<content_hash>/<name>`` keys so the on-disk layout
mirrors the later Supabase Storage per-client prefix.

Writes are atomic (temp file in the destination directory, then ``os.replace``) and all
I/O runs off the event loop via :func:`asyncio.to_thread`. Stdlib only — no third-party
dependency. ``content_type`` is accepted to satisfy the interface but a filesystem has no
object metadata, so it is not persisted.
"""

import asyncio
import os
from pathlib import Path

# This adapter owns its environment-variable name (the core reads only LLM config from
# the environment). The name is fixed by the repo-root ``.env.example``.
ENV_BLOB_DIR = "PDF_EXTRACT_BLOB_DIR"

_FORBIDDEN_SEGMENTS = {"", ".", ".."}


def blob_key(client: str, content_hash: str, name: str) -> str:
    """Build a namespaced key ``<client>/<content_hash>/<name>``.

    Mirrors the later Supabase Storage layout (per-client prefix, then content hash).
    Each part must be a single safe path segment (no separators or traversal).
    """
    for part in (client, content_hash, name):
        _validate_segment(part)
    return f"{client}/{content_hash}/{name}"


def _validate_segment(segment: str) -> None:
    if segment in _FORBIDDEN_SEGMENTS or "/" in segment or "\\" in segment or "\x00" in segment:
        raise ValueError(f"invalid key segment: {segment!r}")


def _relative_parts(key: str) -> list[str]:
    """Split ``key`` into safe path segments or raise ``ValueError``.

    Rejects absolute paths, backslashes, NUL bytes, Windows drive letters, and any
    empty/``.``/``..`` segment, so a key can never escape the store root.
    """
    if not key or key.startswith("/") or "\\" in key or "\x00" in key:
        raise ValueError(f"unsafe blob key: {key!r}")
    if len(key) >= 2 and key[1] == ":":  # Windows drive letter, e.g. "C:"
        raise ValueError(f"unsafe blob key: {key!r}")
    parts = key.split("/")
    for part in parts:
        if part in _FORBIDDEN_SEGMENTS:
            raise ValueError(f"unsafe blob key: {key!r}")
    return parts


class LocalBlobStore:
    """Filesystem-backed byte storage keyed by safe relative path."""

    def __init__(self, root: str | os.PathLike[str] | None = None) -> None:
        resolved = str(root) if root is not None else os.environ.get(ENV_BLOB_DIR)
        if not resolved:
            raise ValueError(
                f"no blob store root: pass root= or set the {ENV_BLOB_DIR} environment variable"
            )
        self._root = Path(resolved).resolve()

    def _path_for(self, key: str) -> Path:
        path = self._root.joinpath(*_relative_parts(key))
        # Defence in depth: the resolved path must stay within root.
        if self._root not in path.resolve().parents and path.resolve() != self._root:
            raise ValueError(f"unsafe blob key: {key!r}")
        return path

    def _put_sync(self, key: str, data: bytes) -> None:
        path = self._path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.parent / f".{path.name}.{os.getpid()}.tmp"
        try:
            with open(tmp, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)

    def _get_sync(self, key: str) -> bytes:
        path = self._path_for(key)
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise KeyError(key) from exc

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        """Store ``data`` under ``key`` atomically and return the key."""
        await asyncio.to_thread(self._put_sync, key, data)
        return key

    async def get(self, key: str) -> bytes:
        """Return the bytes stored under ``key``; raise ``KeyError`` if absent."""
        return await asyncio.to_thread(self._get_sync, key)

    async def exists(self, key: str) -> bool:
        """Return whether ``key`` has stored bytes."""
        return await asyncio.to_thread(lambda: self._path_for(key).is_file())
