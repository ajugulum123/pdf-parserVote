"""Sample domain objects for tests and conformance suites.

These factories build small, valid instances so adapter packages (and the core's own
tests) can exercise the interfaces without hand-rolling fixtures. They are helpers, not
shipped adapters.
"""

from datetime import UTC, date, datetime
from decimal import Decimal

from pdf_extract_core.adapters.llm import JudgeCandidate
from pdf_extract_core.adapters.review import ReviewItem
from pdf_extract_core.models.audit import (
    AuditRecord,
    CallKind,
    CallUsage,
    ComponentVersion,
    GateDecision,
    ModelVersion,
    VersionInfo,
)
from pdf_extract_core.models.config import ModelConfig, ModelSpec
from pdf_extract_core.models.decision import (
    DecisionPath,
    FieldDecision,
    GroundingResult,
    GroundingStatus,
    JudgeResult,
    ReviewDecision,
)
from pdf_extract_core.models.document import (
    Document,
    OcrResult,
    OcrWord,
    Page,
    TriageBand,
    TriageResult,
    document_id,
)
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType, Normalization
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.pricing import PriceBook, PriceEntry

SAMPLE_PDF_BYTES = b"%PDF-1.7\nsample document body\n%%EOF"
SAMPLE_IMAGE_BYTES = b"\x89PNG\r\n\x1a\n-sample-page-image-"


def sample_document_id() -> str:
    return document_id(SAMPLE_PDF_BYTES)


def make_bbox() -> BoundingBox:
    return BoundingBox(x0=10.0, y0=20.0, x1=110.0, y1=48.0)


def make_ocr_result() -> OcrResult:
    return OcrResult(
        words=(
            OcrWord(text="Invoice", bbox=make_bbox(), confidence=0.98),
            OcrWord(text="Total:", bbox=make_bbox(), confidence=0.95),
            OcrWord(text="$1,250.00", bbox=make_bbox(), confidence=0.91),
        )
    )


def make_page(*, with_ocr: bool = True) -> Page:
    return Page(
        page_number=1,
        image_key="docs/sample/page-1.png",
        image_width=1700,
        image_height=2200,
        dpi=200,
        text_layer="Invoice INV-42 Total: $1,250.00 dated 2026-01-15",
        ocr=make_ocr_result() if with_ocr else None,
        triage=TriageResult(band=TriageBand.MESSY, score=0.7, reason="sample"),
    )


def make_document() -> Document:
    return Document(
        document_id=sample_document_id(),
        client_id="client-acme",
        pdf_key="docs/sample/original.pdf",
        pages=(make_page(),),
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
    )


def make_schema() -> FieldSchema:
    return FieldSchema(
        doc_type="invoice",
        fields=(
            FieldSpec(
                name="invoice_number",
                type=FieldType.STRING,
                description="The invoice identifier.",
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
            FieldSpec(
                name="total",
                type=FieldType.CURRENCY,
                description="The grand total.",
                normalization=Normalization.CURRENCY,
                critical=True,
            ),
            FieldSpec(
                name="notes",
                type=FieldType.STRING,
                description="Free-text notes.",
                normalization=Normalization.TRIM_CASEFOLD,
                critical=False,
            ),
        ),
    )


def make_judge_candidates() -> tuple[JudgeCandidate, ...]:
    return (
        JudgeCandidate(candidate_id="c1", value="INV-42"),
        JudgeCandidate(candidate_id="c2", value="INV-43"),
    )


def make_review_item() -> ReviewItem:
    return ReviewItem(
        item_id="review-1",
        document_id=sample_document_id(),
        field_name="invoice_number",
        candidates=("INV-42", "INV-43"),
        crop_key="docs/sample/page-1.png",
        page_number=1,
    )


def make_review_decision(item_id: str = "review-1") -> ReviewDecision:
    return ReviewDecision(
        item_id=item_id,
        reviewer_id="reviewer-1",
        chosen_value="INV-42",
        decided_at=datetime(2026, 1, 16, tzinfo=UTC),
        note="confirmed against page",
    )


def make_price_book() -> PriceBook:
    return PriceBook(
        as_of=date(2026, 1, 1),
        entries=(
            PriceEntry(
                model_name="claude-sonnet-5-5",
                input_per_mtok=Decimal("3"),
                output_per_mtok=Decimal("15"),
                as_of=date(2026, 1, 1),
            ),
            PriceEntry(
                model_name="gemini-sample",
                input_per_mtok=Decimal("1"),
                output_per_mtok=Decimal("5"),
                as_of=date(2026, 1, 1),
            ),
            PriceEntry(
                model_name="claude-opus-5-5",
                input_per_mtok=Decimal("15"),
                output_per_mtok=Decimal("75"),
                as_of=date(2026, 1, 1),
            ),
        ),
    )


def make_model_config() -> ModelConfig:
    return ModelConfig(
        llm_a=ModelSpec(
            provider="anthropic",
            model_name="claude-sonnet-5-5",
            prompt_version="extract-v1",
            input_mode="text",
        ),
        llm_b=ModelSpec(
            provider="google",
            model_name="gemini-sample",
            prompt_version="extract-v1",
            input_mode="image",
        ),
        judge=ModelSpec(
            provider="anthropic",
            model_name="claude-opus-5-5",
            prompt_version="judge-v1",
        ),
    )


def make_version_info() -> VersionInfo:
    return VersionInfo(
        python="3.11.0",
        pdf_library=ComponentVersion(name="pymupdf", version="1.24.0"),
        ocr_engine=ComponentVersion(name="tesseract", version="5.5.1"),
        models=(
            ModelVersion(
                role="llm_a",
                provider="anthropic",
                model_name="claude-sonnet-5-5",
                prompt_version="extract-v1",
            ),
        ),
    )


def make_field_decision() -> FieldDecision:
    return FieldDecision(
        field_name="invoice_number",
        final_value="INV-42",
        path=DecisionPath.ACCEPTED,
        grounding=GroundingResult(
            status=GroundingStatus.FOUND, page_number=1, snippet="INV-42", match_score=1.0
        ),
        votes=(
            Vote.abstain(VoteSource.PARSER, "no parser"),
            Vote.value(VoteSource.LLM_A, "INV-42", "inv-42", page_number=1),
            Vote.value(VoteSource.LLM_B, "INV-42", "inv-42", page_number=1),
        ),
        judge=JudgeResult(chosen_value="INV-42", snippet="INV-42", page_number=1),
    )


def make_audit_record() -> AuditRecord:
    now = datetime(2026, 1, 16, 12, 0, tzinfo=UTC)
    return AuditRecord(
        document_id=sample_document_id(),
        client_id="client-acme",
        versions=make_version_info(),
        gate_decisions=(
            GateDecision(
                gate="triage",
                outcome="messy",
                reason="sample",
                page_number=1,
                timestamp=now,
            ),
        ),
        field_decisions=(make_field_decision(),),
        usages=(
            CallUsage(
                call_id="call-1",
                kind=CallKind.LLM_EXTRACT,
                source="llm_a",
                model_name="claude-sonnet-5-5",
                prompt_version="extract-v1",
                input_tokens=1200,
                output_tokens=80,
                timestamp=now,
                cost=Decimal("0.0048"),
                price_as_of="2026-01-01",
            ),
        ),
        started_at=now,
        finished_at=now,
    )
