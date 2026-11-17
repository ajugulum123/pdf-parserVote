"""The public surface is importable and the adapter Protocols are runtime-checkable."""

import pdf_extract_core as core
from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import LlmProvider
from pdf_extract_core.adapters.ocr import OcrEngine
from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.adapters.review import ReviewQueue
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)


def test_all_exports_present() -> None:
    for name in core.__all__:
        assert hasattr(core, name), f"missing public export: {name}"


def test_version_exposed() -> None:
    assert core.__version__ == "0.1.0"


def test_key_symbols_are_exported() -> None:
    for name in ("Document", "FieldSchema", "AuditRecord", "run", "load_model_config"):
        assert name in core.__all__


def test_fakes_satisfy_runtime_protocols() -> None:
    assert isinstance(FakeBlobStore(), BlobStore)
    assert isinstance(FakeOcrEngine(), OcrEngine)
    assert isinstance(FakeLlmProvider(), LlmProvider)
    assert isinstance(FakeRecordStore(), RecordStore)
    assert isinstance(FakeReviewQueue(), ReviewQueue)
