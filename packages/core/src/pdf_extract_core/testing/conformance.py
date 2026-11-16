"""Reusable, per-interface conformance suites.

Each adapter package (Tesseract OCR, the two LLM providers, the local blob store, the
record store, the review queue) subclasses one of these and implements the factory
method, so every adapter is held to the same behavioral contract the fakes pass::

    from pdf_extract_core.testing.conformance import BlobStoreConformance

    class TestLocalBlobStore(BlobStoreConformance):
        def make_blob_store(self) -> BlobStore:
            return LocalBlobStore(tmp_path)

pytest collects the ``Test*`` subclass and runs the inherited ``test_*`` methods. The
base classes are not named ``Test*``, so they are never collected on their own. The
methods drive the async adapter methods with :func:`asyncio.run`, so no pytest plugin is
required.
"""

import asyncio

import pytest

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import ExtractResult, JudgeOutput, LlmProvider
from pdf_extract_core.adapters.ocr import OcrEngine
from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.adapters.review import ReviewQueue
from pdf_extract_core.models.config import InputMode
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus, ReviewDecision
from pdf_extract_core.models.document import OcrResult
from pdf_extract_core.testing import samples


class BlobStoreConformance:
    """Contract for :class:`~pdf_extract_core.adapters.blob.BlobStore`."""

    def make_blob_store(self) -> BlobStore:
        raise NotImplementedError

    def test_is_blob_store(self) -> None:
        assert isinstance(self.make_blob_store(), BlobStore)

    def test_put_get_roundtrip(self) -> None:
        async def check() -> None:
            store = self.make_blob_store()
            returned = await store.put("docs/x/page-1.png", b"bytes-1", "image/png")
            assert isinstance(returned, str) and returned
            assert await store.exists("docs/x/page-1.png") is True
            assert await store.get("docs/x/page-1.png") == b"bytes-1"

        asyncio.run(check())

    def test_missing_key(self) -> None:
        async def check() -> None:
            store = self.make_blob_store()
            assert await store.exists("docs/absent") is False
            with pytest.raises(KeyError):
                await store.get("docs/absent")

        asyncio.run(check())


class OcrEngineConformance:
    """Contract for :class:`~pdf_extract_core.adapters.ocr.OcrEngine`."""

    def make_ocr_engine(self) -> OcrEngine:
        raise NotImplementedError

    def ocr_input(self) -> bytes:
        """Encoded page image to OCR; override with a real image for a real engine."""
        return samples.SAMPLE_IMAGE_BYTES

    def test_is_ocr_engine(self) -> None:
        assert isinstance(self.make_ocr_engine(), OcrEngine)

    def test_engine_version(self) -> None:
        version = self.make_ocr_engine().engine_version()
        assert version.name and version.version

    def test_ocr_returns_result(self) -> None:
        async def check() -> None:
            result = await self.make_ocr_engine().ocr(self.ocr_input())
            assert isinstance(result, OcrResult)
            assert 0.0 <= result.mean_confidence <= 1.0
            for word in result.words:
                assert 0.0 <= word.confidence <= 1.0

        asyncio.run(check())


class LlmProviderConformance:
    """Contract for :class:`~pdf_extract_core.adapters.llm.LlmProvider`."""

    def make_llm_provider(self) -> LlmProvider:
        raise NotImplementedError

    def input_mode(self) -> InputMode:
        return "text"

    def test_is_llm_provider(self) -> None:
        assert isinstance(self.make_llm_provider(), LlmProvider)

    def test_model_version(self) -> None:
        version = self.make_llm_provider().model_version()
        assert version.provider and version.model_name and version.prompt_version

    def test_extract_covers_every_field(self) -> None:
        async def check() -> None:
            provider = self.make_llm_provider()
            schema = samples.make_schema()
            result = await provider.extract(samples.make_page(), schema, self.input_mode())
            assert isinstance(result, ExtractResult)
            # Every schema field must be present, carrying a value or an explicit None.
            assert set(schema.field_names) <= set(result.values)

        asyncio.run(check())

    def test_judge_never_invents_a_value(self) -> None:
        async def check() -> None:
            provider = self.make_llm_provider()
            candidates = samples.make_judge_candidates()
            grounding = [GroundingResult(status=GroundingStatus.NOT_FOUND) for _ in candidates]
            output = await provider.judge(candidates, b"crop-bytes", grounding)
            assert isinstance(output, JudgeOutput)
            chosen = output.result.chosen_value
            assert chosen is None or chosen in {c.value for c in candidates}

        asyncio.run(check())


class RecordStoreConformance:
    """Contract for :class:`~pdf_extract_core.adapters.record.RecordStore`."""

    def make_record_store(self) -> RecordStore:
        raise NotImplementedError

    def test_is_record_store(self) -> None:
        assert isinstance(self.make_record_store(), RecordStore)

    def test_document_roundtrip(self) -> None:
        async def check() -> None:
            store = self.make_record_store()
            document = samples.make_document()
            assert await store.get_document(document.document_id) is None
            await store.save_document(document)
            fetched = await store.get_document(document.document_id)
            assert fetched is not None
            assert fetched.document_id == document.document_id

        asyncio.run(check())

    def test_audit_roundtrip(self) -> None:
        async def check() -> None:
            store = self.make_record_store()
            record = samples.make_audit_record()
            assert await store.get_audit_record(record.document_id) is None
            await store.save_audit_record(record)
            fetched = await store.get_audit_record(record.document_id)
            assert fetched is not None
            assert fetched.document_id == record.document_id
            assert len(fetched.field_decisions) == len(record.field_decisions)

        asyncio.run(check())


class ReviewQueueConformance:
    """Contract for :class:`~pdf_extract_core.adapters.review.ReviewQueue`."""

    def make_review_queue(self) -> ReviewQueue:
        raise NotImplementedError

    async def resolve(self, queue: ReviewQueue, item_id: str, decision: ReviewDecision) -> None:
        """Make ``await_decision(item_id)`` return ``decision``.

        Subclasses implement this however their queue is resolved (preload a decision,
        post to a store, schedule a background resolver).
        """
        raise NotImplementedError

    def test_is_review_queue(self) -> None:
        assert isinstance(self.make_review_queue(), ReviewQueue)

    def test_enqueue_and_await(self) -> None:
        async def check() -> None:
            queue = self.make_review_queue()
            item = samples.make_review_item()
            returned_id = await queue.enqueue(item)
            assert isinstance(returned_id, str) and returned_id
            decision = samples.make_review_decision(item.item_id)
            await self.resolve(queue, item.item_id, decision)
            got = await queue.await_decision(item.item_id)
            assert got.chosen_value == decision.chosen_value

        asyncio.run(check())
