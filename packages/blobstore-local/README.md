# pdf-extract-blobstore-local

A local-filesystem `BlobStore` adapter for pdf-extract. It stores and retrieves opaque
bytes — original PDFs, rendered page images and OCR JSON — under a root directory,
implementing the core `pdf_extract_core.adapters.blob.BlobStore` interface
(`put` / `get` / `exists`, all async).

## What it does
- Stores bytes keyed by a `/`-separated relative path. `blob_key(client, content_hash,
  name)` builds `<client>/<content_hash>/<name>` keys, so the on-disk layout mirrors the
  later Supabase Storage per-client prefix.
- **Safe keys:** rejects absolute paths, `..`/`.` segments, backslashes, NUL bytes and
  Windows drive letters, so a key can never escape the root (`ValueError`).
- **Atomic writes:** writes to a temp file in the destination directory, then
  `os.replace`.
- **Async I/O:** blocking filesystem calls run off the event loop via
  `asyncio.to_thread`. Standard library only — no third-party dependency.

`content_type` is accepted to satisfy the interface but not persisted: a filesystem has
no object metadata. `get` raises `KeyError` for a missing key; `exists` returns `False`.

## What it needs
- Python 3.11+ and `pdf-extract-core` (workspace dependency).
- A storage root: pass `root=` to `LocalBlobStore`, or set the `PDF_EXTRACT_BLOB_DIR`
  environment variable. The root is created on first write.

## Usage
```python
from pdf_extract_blobstore_local import LocalBlobStore, blob_key

store = LocalBlobStore("/data/blobs")  # or LocalBlobStore() to read PDF_EXTRACT_BLOB_DIR
key = blob_key("acme", "sha256hex", "page-1.png")
await store.put(key, image_bytes, "image/png")
data = await store.get(key)
```
