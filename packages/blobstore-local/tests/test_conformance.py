import tempfile

from pdf_extract_blobstore_local import LocalBlobStore

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.testing.conformance import BlobStoreConformance


class TestLocalBlobStore(BlobStoreConformance):
    def make_blob_store(self) -> BlobStore:
        # A fresh temp dir per store keeps the "missing key" checks honest.
        self._tmp = tempfile.TemporaryDirectory()
        return LocalBlobStore(self._tmp.name)
