"""Shared test-double wiring for the examples.

Builds :class:`~pdf_extract_core.PipelineDeps` from the shipped in-memory fakes so each
example is deterministic and needs no API keys. Not part of the public example surface;
the per-example modules import it to avoid repeating the adapter wiring.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pdf_extract_core import (
    Document,
    DocumentParser,
    JudgeResult,
    Page,
    PipelineDeps,
    VotingPolicy,
    document_id,
)
from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)
from pdf_extract_core.testing.samples import (
    SAMPLE_IMAGE_BYTES,
    make_model_config,
    make_price_book,
)


def make_deps(
    *,
    values_a: dict[str, str | None],
    values_b: dict[str, str | None],
    parser: DocumentParser | None = None,
    judge_accepts: tuple[str, ...] = (),
    judge_result: JudgeResult | None = None,
    policy: VotingPolicy | None = None,
) -> PipelineDeps:
    """Wire the fakes into pipeline dependencies with configurable voter answers."""
    return PipelineDeps(
        ocr=FakeOcrEngine(),
        llm_a=FakeLlmProvider(role="llm_a", values=values_a),
        llm_b=FakeLlmProvider(role="llm_b", values=values_b),
        judge=FakeLlmProvider(role="judge", judge_accepts=judge_accepts, judge_result=judge_result),
        blob=FakeBlobStore(),
        record=FakeRecordStore(),
        review=FakeReviewQueue(),
        pricebook=make_price_book(),
        models=make_model_config(),
        parser=parser,
        policy=policy or VotingPolicy(),
    )


def single_page_document(text: str, *, client_id: str, pdf_bytes: bytes) -> Document:
    """A one-page document carrying ``text`` as its text layer."""
    page = Page(
        page_number=1,
        image_key=f"{client_id}/page-1.png",
        image_width=1700,
        image_height=2200,
        dpi=200,
        text_layer=text,
    )
    return Document(
        document_id=document_id(pdf_bytes),
        client_id=client_id,
        pdf_key=f"{client_id}/original.pdf",
        pages=(page,),
        created_at=datetime.now(UTC),
    )


async def seed_page_images(blob: BlobStore, document: Document) -> None:
    """Store a placeholder image for each page, as a renderer would in production.

    The judge crops the page region from the stored image, and OCR reads it, so the blob
    store must hold something under each ``image_key`` before a run that may escalate.
    """
    for page in document.pages:
        if page.image_key is not None:
            await blob.put(page.image_key, SAMPLE_IMAGE_BYTES, "image/png")
