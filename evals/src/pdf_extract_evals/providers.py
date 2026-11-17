"""Build the pipeline's adapters for an eval document from its recorded responses.

An eval run needs no API keys: the two LLM voters and the judge are the shipped
:class:`~pdf_extract_core.testing.fakes.FakeLlmProvider`, programmed from the document's
:class:`~pdf_extract_evals.dataset.VoterResponses`. The parser is the real
:class:`~pdf_extract_core.parsers.invoice.InvoiceParser`, grounding and triage run for real,
and the fake blob store and review queue are preloaded so the judge crop and the human
fallback resolve deterministically. Costs are priced from a real :class:`PriceBook`.

Switching to real providers is :func:`pdf_extract_evals.real_providers.build_real_deps`.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.cost import load_price_book
from pdf_extract_core.models.config import ModelConfig, ModelSpec
from pdf_extract_core.models.decision import ReviewDecision
from pdf_extract_core.models.document import Document, Page
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_core.parsers.invoice import InvoiceParser
from pdf_extract_core.pipeline import PipelineDeps
from pdf_extract_core.pricing import PriceBook
from pdf_extract_core.review import review_item_id
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)
from pdf_extract_evals.dataset import GroundTruthDoc, PageSpec

# A canned page image so the judge crop and any OCR pass have bytes to work on. The fakes
# ignore the content; it only needs to exist in the blob store under each page's key.
_PAGE_IMAGE = samples.SAMPLE_IMAGE_BYTES
_REVIEWER_ID = "eval-oracle"


def default_models() -> ModelConfig:
    """The model roles the eval prices against — names that exist in ``config/prices.yaml``.

    Matches the captain's decisions (llm_a = Claude Sonnet text, llm_b = Gemini image,
    judge = Claude Opus) so the pipeline's recorded cost is priced from the real book.
    """
    return ModelConfig(
        llm_a=ModelSpec(
            provider="anthropic",
            model_name="claude-sonnet-5-5",
            prompt_version="extract-v1",
            input_mode="text",
        ),
        llm_b=ModelSpec(
            provider="google",
            model_name="gemini-2.5-flash",
            prompt_version="extract-v1",
            input_mode="image",
        ),
        judge=ModelSpec(
            provider="anthropic",
            model_name="claude-opus-5-5",
            prompt_version="judge-v1",
        ),
    )


def _image_key(doc_id: str, spec: PageSpec) -> str:
    return spec.image_key or f"{doc_id}/page-{spec.page_number}.png"


def build_document(doc: GroundTruthDoc) -> Document:
    """Build a core :class:`Document` from an eval document's page specs."""
    pages = tuple(
        Page(
            page_number=spec.page_number,
            image_key=_image_key(doc.doc_id, spec),
            image_width=spec.image_width,
            image_height=spec.image_height,
            dpi=spec.dpi,
            text_layer=spec.text_layer,
        )
        for spec in doc.pages
    )
    return Document(
        document_id=doc.doc_id,
        client_id=doc.client_id,
        pdf_key=f"{doc.doc_id}/original.pdf",
        pages=pages,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _judge_accepts(doc: GroundTruthDoc) -> frozenset[str]:
    return frozenset(v for v in doc.voters.judge.values() if v is not None)


def _preloaded_review_queue(doc: GroundTruthDoc, schema: FieldSchema) -> FakeReviewQueue:
    """A review queue whose oracle returns the ground-truth value for any escalated field."""
    queue = FakeReviewQueue()
    decided_at = datetime(2026, 1, 2, tzinfo=UTC)
    for name in schema.field_names:
        queue.preload(
            ReviewDecision(
                item_id=review_item_id(doc.doc_id, name),
                reviewer_id=_REVIEWER_ID,
                chosen_value=doc.ground_truth.get(name),
                decided_at=decided_at,
                note="eval ground-truth oracle",
            )
        )
    return queue


async def preload_page_images(blob: BlobStore, doc: GroundTruthDoc) -> None:
    """Put a canned page image under each page's key, for the judge crop and any OCR."""
    for spec in doc.pages:
        await blob.put(_image_key(doc.doc_id, spec), _PAGE_IMAGE, "image/png")


def build_fake_deps(
    doc: GroundTruthDoc,
    schema: FieldSchema,
    *,
    pricebook: PriceBook | None = None,
    models: ModelConfig | None = None,
) -> PipelineDeps:
    """Wire :class:`PipelineDeps` for ``doc`` from its recorded voter responses.

    The returned deps' blob store is empty; call :func:`preload_page_images` on it before
    running the pipeline so the judge crop and any OCR pass find the page image.
    """
    models = models or default_models()
    pricebook = pricebook or load_price_book()

    return PipelineDeps(
        ocr=FakeOcrEngine(),
        llm_a=FakeLlmProvider(role="llm_a", values=dict(doc.voters.llm_a)),
        llm_b=FakeLlmProvider(role="llm_b", values=dict(doc.voters.llm_b)),
        judge=FakeLlmProvider(role="judge", judge_accepts=tuple(_judge_accepts(doc))),
        blob=FakeBlobStore(),
        record=FakeRecordStore(),
        review=_preloaded_review_queue(doc, schema),
        pricebook=pricebook,
        models=models,
        parser=InvoiceParser(),
    )
