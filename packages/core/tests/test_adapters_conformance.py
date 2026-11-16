"""Run the shipped per-interface conformance suites against the fakes.

This proves the suites the six adapter workers will reuse actually hold (and that the
fakes satisfy every interface). Each worker writes the same kind of subclass against its
real adapter.
"""

from typing import cast

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import LlmProvider
from pdf_extract_core.adapters.ocr import OcrEngine
from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.adapters.review import ReviewQueue
from pdf_extract_core.models.decision import ReviewDecision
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


class TestFakeBlobStore(BlobStoreConformance):
    def make_blob_store(self) -> BlobStore:
        return FakeBlobStore()


class TestFakeOcrEngine(OcrEngineConformance):
    def make_ocr_engine(self) -> OcrEngine:
        return FakeOcrEngine()


class TestFakeLlmProvider(LlmProviderConformance):
    def make_llm_provider(self) -> LlmProvider:
        return FakeLlmProvider()


class TestFakeRecordStore(RecordStoreConformance):
    def make_record_store(self) -> RecordStore:
        return FakeRecordStore()


class TestFakeReviewQueue(ReviewQueueConformance):
    def make_review_queue(self) -> ReviewQueue:
        return FakeReviewQueue()

    async def resolve(self, queue: ReviewQueue, item_id: str, decision: ReviewDecision) -> None:
        cast(FakeReviewQueue, queue).preload(decision)
