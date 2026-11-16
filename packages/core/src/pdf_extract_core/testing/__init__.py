"""Testing utilities shipped for adapter packages.

Sample object factories (:mod:`~pdf_extract_core.testing.samples`) and the reusable
per-interface conformance suites (:mod:`~pdf_extract_core.testing.conformance`) that the
six adapter workers reuse to prove their adapters against the interfaces. These are test
helpers, not shipped adapters.
"""

from pdf_extract_core.testing.conformance import (
    BlobStoreConformance,
    LlmProviderConformance,
    OcrEngineConformance,
    RecordStoreConformance,
    ReviewQueueConformance,
)
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)

__all__ = [
    "BlobStoreConformance",
    "FakeBlobStore",
    "FakeLlmProvider",
    "FakeOcrEngine",
    "FakeRecordStore",
    "FakeReviewQueue",
    "LlmProviderConformance",
    "OcrEngineConformance",
    "RecordStoreConformance",
    "ReviewQueueConformance",
]
