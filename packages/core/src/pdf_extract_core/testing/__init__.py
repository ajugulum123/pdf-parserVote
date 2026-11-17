"""Testing utilities shipped for adapter packages.

Sample object factories (:mod:`~pdf_extract_core.testing.samples`) and the reusable
per-interface conformance suites (:mod:`~pdf_extract_core.testing.conformance`) that the
six adapter workers reuse to prove their adapters against the interfaces. These are test
helpers, not shipped adapters.

The conformance suites import ``pytest`` (installed via the ``testing`` extra). The fakes and
samples do **not**, so they are usable after a plain ``pip install pdf-extract-core`` — e.g. in
the README quickstart. To keep that true, the ``*Conformance`` names are imported **lazily**
here (PEP 562): touching one without the ``testing`` extra raises a clear ``ImportError``
pointing at the extra, while importing :mod:`~pdf_extract_core.testing.fakes` or
:mod:`~pdf_extract_core.testing.samples` never pulls in pytest.
"""

from typing import TYPE_CHECKING, Any

from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)

if TYPE_CHECKING:
    from pdf_extract_core.testing.conformance import (
        BlobStoreConformance,
        LlmProviderConformance,
        OcrEngineConformance,
        RecordStoreConformance,
        ReviewQueueConformance,
    )

_CONFORMANCE_NAMES = frozenset(
    {
        "BlobStoreConformance",
        "LlmProviderConformance",
        "OcrEngineConformance",
        "RecordStoreConformance",
        "ReviewQueueConformance",
    }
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


def __getattr__(name: str) -> Any:
    """Load the pytest-dependent conformance suites only when one is accessed."""
    if name in _CONFORMANCE_NAMES:
        try:
            from pdf_extract_core.testing import conformance
        except ImportError as exc:  # pragma: no cover - exercised via the test below
            raise ImportError(
                f"{name} requires pytest; install the 'testing' extra "
                "(pip install 'pdf-extract-core[testing]')."
            ) from exc
        return getattr(conformance, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
