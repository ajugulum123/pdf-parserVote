import asyncio
from pathlib import Path

import pytest
from pdf_extract_blobstore_local import ENV_BLOB_DIR, LocalBlobStore, blob_key


def test_version_exposed() -> None:
    import pdf_extract_blobstore_local

    assert pdf_extract_blobstore_local.__version__ == "0.0.0"


def test_root_from_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ENV_BLOB_DIR, str(tmp_path))
    store = LocalBlobStore()
    key = asyncio.run(store.put("docs/a/f.bin", b"x", "application/octet-stream"))
    assert key == "docs/a/f.bin"
    assert (tmp_path / "docs" / "a" / "f.bin").read_bytes() == b"x"


def test_explicit_root_wins_over_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ENV_BLOB_DIR, str(tmp_path / "env"))
    explicit = tmp_path / "explicit"
    store = LocalBlobStore(explicit)
    asyncio.run(store.put("k", b"y", "text/plain"))
    assert (explicit / "k").read_bytes() == b"y"


def test_missing_root_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_BLOB_DIR, raising=False)
    with pytest.raises(ValueError, match="no blob store root"):
        LocalBlobStore()


def test_namespaced_layout(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    key = blob_key("acme", "deadbeef", "page-1.png")
    assert key == "acme/deadbeef/page-1.png"
    asyncio.run(store.put(key, b"img", "image/png"))
    assert (tmp_path / "acme" / "deadbeef" / "page-1.png").is_file()


def test_blob_key_rejects_unsafe_parts() -> None:
    for bad in ("..", "a/b", "", "x\\y", "n\x00l"):
        with pytest.raises(ValueError):
            blob_key("client", "hash", bad)


def test_overwrite_is_atomic(tmp_path: Path) -> None:
    store = LocalBlobStore(tmp_path)
    asyncio.run(store.put("k", b"first", "text/plain"))
    asyncio.run(store.put("k", b"second", "text/plain"))
    assert asyncio.run(store.get("k")) == b"second"
    # No leftover temp files.
    assert [p.name for p in tmp_path.iterdir()] == ["k"]


@pytest.mark.parametrize(
    "bad_key",
    ["/abs", "../escape", "a/../../b", ".", "a/./b", "", "back\\slash", "C:/x", "nul\x00"],
)
def test_unsafe_keys_rejected(tmp_path: Path, bad_key: str) -> None:
    store = LocalBlobStore(tmp_path)
    with pytest.raises(ValueError):
        asyncio.run(store.put(bad_key, b"x", "text/plain"))
    with pytest.raises(ValueError):
        asyncio.run(store.exists(bad_key))


def test_no_traversal_escapes_root(tmp_path: Path) -> None:
    root = tmp_path / "root"
    store = LocalBlobStore(root)
    with pytest.raises(ValueError):
        asyncio.run(store.put("../outside.txt", b"x", "text/plain"))
    assert not (tmp_path / "outside.txt").exists()
