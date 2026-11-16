"""Additional stubbed-pipeline paths: rejection, ungrounded judge, OCR skip.

These exercise the placeholder gate branches that the toy end-to-end run does not, so
the wiring is covered before Phases 2-4 replace the stub logic.
"""

import asyncio
from datetime import UTC, datetime

from pdf_extract_core.adapters.llm import TokenUsage
from pdf_extract_core.models.audit import AuditRecord, CallKind, ComponentVersion
from pdf_extract_core.models.decision import DecisionPath
from pdf_extract_core.models.document import (
    Document,
    Page,
    TriageBand,
    TriageResult,
    document_id,
)
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType, Normalization
from pdf_extract_core.pipeline import PipelineDeps, run
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)

DOC_ID = document_id(b"branches")
IMAGE_KEY = "docs/branch/page-1.png"


def _single_field_schema(*, critical: bool) -> FieldSchema:
    return FieldSchema(
        doc_type="memo",
        fields=(
            FieldSpec(
                name="ref",
                type=FieldType.STRING,
                normalization=Normalization.TRIM_CASEFOLD,
                critical=critical,
            ),
        ),
    )


def _document(*, clean: bool) -> Document:
    page = Page(
        page_number=1,
        image_key=IMAGE_KEY,
        image_width=1000,
        image_height=1400,
        dpi=150,
        text_layer="Reference ABC-1 on file",
        ocr=samples.make_ocr_result() if clean else None,
        triage=TriageResult(
            band=TriageBand.CLEAN if clean else TriageBand.MESSY, score=0.1, reason="t"
        ),
    )
    return Document(
        document_id=DOC_ID,
        client_id="c",
        pages=(page,),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _deps(
    *,
    a_val: str | None,
    b_val: str | None,
    judge_accepts: list[str],
    review: FakeReviewQueue,
    blob: FakeBlobStore,
    record: FakeRecordStore,
) -> PipelineDeps:
    usage = TokenUsage(input_tokens=100, output_tokens=10)
    return PipelineDeps(
        ocr=FakeOcrEngine(),
        llm_a=FakeLlmProvider(role="llm_a", model_name="claude-sonnet-5-5", values={"ref": a_val}),
        llm_b=FakeLlmProvider(role="llm_b", model_name="gemini-sample", values={"ref": b_val}),
        judge=FakeLlmProvider(
            role="judge", model_name="claude-opus-5-5", judge_accepts=judge_accepts, usage=usage
        ),
        blob=blob,
        record=record,
        review=review,
        pricebook=samples.make_price_book(),
        models=samples.make_model_config(),
        pdf_library=ComponentVersion(name="pymupdf", version="1.24.0"),
    )


def _run(
    *,
    clean: bool,
    a_val: str | None,
    b_val: str | None,
    judge_accepts: list[str],
    critical: bool = True,
    review_value: str | None = "ABC-1",
) -> tuple[AuditRecord, FakeBlobStore, FakeReviewQueue]:
    blob = FakeBlobStore()
    record = FakeRecordStore()
    review = FakeReviewQueue()
    review.preload(
        samples.make_review_decision(f"{DOC_ID}:ref").model_copy(
            update={"chosen_value": review_value}
        )
    )
    deps = _deps(
        a_val=a_val,
        b_val=b_val,
        judge_accepts=judge_accepts,
        review=review,
        blob=blob,
        record=record,
    )

    async def go() -> AuditRecord:
        await blob.put(IMAGE_KEY, b"png", "image/png")
        return await run(_document(clean=clean), _single_field_schema(critical=critical), deps)

    return asyncio.run(go()), blob, review


def test_both_abstain_is_rejected() -> None:
    audit, _, review = _run(clean=False, a_val=None, b_val=None, judge_accepts=[])
    decision = audit.field_decisions[0]
    assert decision.path is DecisionPath.REJECTED
    assert decision.final_value is None
    assert review.enqueued == []


def test_judge_pick_not_grounded_goes_to_human() -> None:
    # Candidates disagree; judge "picks" a value absent from the page text.
    audit, _, review = _run(
        clean=False,
        a_val="XYZ-9",
        b_val="QRS-7",
        judge_accepts=["xyz-9"],
        review_value="XYZ-9",
    )
    decision = audit.field_decisions[0]
    assert decision.path is DecisionPath.HUMAN
    assert decision.judge is not None
    assert [i.field_name for i in review.enqueued] == ["ref"]


def test_clean_page_skips_ocr() -> None:
    audit, blob, _ = _run(clean=True, a_val="ABC-1", b_val="ABC-1", judge_accepts=[])
    assert all(u.kind is not CallKind.OCR for u in audit.usages)
    assert {g.gate for g in audit.gate_decisions}.isdisjoint({"ocr"})
    assert asyncio.run(blob.exists(f"{IMAGE_KEY}.ocr.json")) is False


def test_noncritical_agreement_accepts_even_if_ungrounded() -> None:
    audit, _, _ = _run(
        clean=False,
        a_val="not-on-page",
        b_val="not-on-page",
        judge_accepts=[],
        critical=False,
    )
    decision = audit.field_decisions[0]
    assert decision.path is DecisionPath.ACCEPTED
    assert decision.grounding.found is False


def test_critical_agreement_ungrounded_escalates() -> None:
    # Both agree but the value is not on the page; a critical field must not accept.
    audit, _, review = _run(
        clean=False,
        a_val="not-on-page",
        b_val="not-on-page",
        judge_accepts=[],
        critical=True,
    )
    decision = audit.field_decisions[0]
    assert decision.path is DecisionPath.HUMAN
    assert [i.field_name for i in review.enqueued] == ["ref"]
