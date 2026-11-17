"""Phase-5 Done-when proof.

A full pipeline run on a sample invoice, with a per-type validation rule set, produces one
AuditRecord that carries every gate decision (triage, OCR, voting, judge, validation,
review), the votes for every field, a judge result, the component/model versions and the
per-call cost. The cost estimator, fed the same token model, then reconciles against the
cost the run actually recorded — within margin — and the recorded cost sits inside the
plan's sanity range.
"""

import asyncio
from datetime import UTC, datetime

from pdf_extract_core.adapters.llm import TokenUsage
from pdf_extract_core.audit import decision_for_field, gate_decisions_for
from pdf_extract_core.cost.estimate import CostModel, reconcile
from pdf_extract_core.cost.prices import load_price_book
from pdf_extract_core.models.audit import AuditRecord, ComponentVersion
from pdf_extract_core.models.decision import DecisionPath, ReviewDecision
from pdf_extract_core.models.document import Document, Page, TriageBand, TriageResult, document_id
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType, Normalization
from pdf_extract_core.models.vote import VoteSource
from pdf_extract_core.pipeline import PipelineDeps, run
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)
from pdf_extract_core.validation.rules import SumEquals, ValidationRuleSet

DOC_ID = document_id(b"phase 5 sample invoice")
IMAGE_KEY = "docs/sample/page-1.png"
TEXT = (
    "Invoice INV-7\n"
    "Date: 2026-01-15\n"
    "Vendor: Acme Corporation\n"
    "Subtotal: 100\n"
    "Tax: 5\n"
    "Total Due: 200\n"
)
_SUM_RULE = SumEquals(total="total", parts=("subtotal", "tax"))


def _schema() -> FieldSchema:
    return FieldSchema(
        doc_type="invoice",
        fields=(
            FieldSpec(
                name="invoice_number",
                type=FieldType.STRING,
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
            FieldSpec(
                name="vendor",
                type=FieldType.STRING,
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
            FieldSpec(
                name="subtotal", type=FieldType.CURRENCY, normalization=Normalization.CURRENCY
            ),
            FieldSpec(name="tax", type=FieldType.CURRENCY, normalization=Normalization.CURRENCY),
            FieldSpec(name="total", type=FieldType.CURRENCY, normalization=Normalization.CURRENCY),
            FieldSpec(
                name="date",
                type=FieldType.DATE,
                normalization=Normalization.ISO_DATE,
                critical=True,
            ),
        ),
    )


def _document() -> Document:
    page = Page(
        page_number=1,
        image_key=IMAGE_KEY,
        image_width=1700,
        image_height=2200,
        dpi=200,
        text_layer=TEXT,
        ocr=None,  # messy page forces the OCR adapter to run
        triage=TriageResult(band=TriageBand.MESSY, score=0.7, reason="sample"),
    )
    return Document(
        document_id=DOC_ID,
        client_id="client-acme",
        pdf_key="docs/sample/original.pdf",
        pages=(page,),
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
    )


def _common() -> dict[str, str | None]:
    return {
        "invoice_number": "INV-7",
        "subtotal": "100",
        "tax": "5",
        "total": "200",
        "date": "2026-01-15",
    }


def _run() -> AuditRecord:
    llm_a = FakeLlmProvider(
        role="llm_a",
        provider="anthropic",
        model_name="claude-sonnet-5-5",
        values={**_common(), "vendor": "Acme Corporation"},
        usage=TokenUsage(input_tokens=1500, output_tokens=120),
    )
    llm_b = FakeLlmProvider(
        role="llm_b",
        provider="google",
        model_name="gemini-2.5-flash",
        values={**_common(), "vendor": "Acme Corp Inc"},  # disagrees → critical escalation
        usage=TokenUsage(input_tokens=1500, output_tokens=120),
    )
    judge = FakeLlmProvider(
        role="judge",
        provider="anthropic",
        model_name="claude-opus-5-5",
        judge_accepts=["Acme Corporation"],
        usage=TokenUsage(input_tokens=1200, output_tokens=80),
    )
    blob = FakeBlobStore()
    review = FakeReviewQueue()
    review.preload(
        ReviewDecision(
            item_id=f"{DOC_ID}:validation:{_SUM_RULE.name}",
            reviewer_id="reviewer-7",
            chosen_value=None,
            decided_at=datetime(2026, 1, 16, tzinfo=UTC),
            note="totals reconciled by hand",
        )
    )
    deps = PipelineDeps(
        ocr=FakeOcrEngine(),
        llm_a=llm_a,
        llm_b=llm_b,
        judge=judge,
        blob=blob,
        record=FakeRecordStore(),
        review=review,
        pricebook=load_price_book(),
        models=_models(),
        pdf_library=ComponentVersion(name="pymupdf", version="1.24.0"),
        parser=None,
        ruleset=ValidationRuleSet(by_doc_type={"invoice": (_SUM_RULE,)}),
    )

    async def go() -> AuditRecord:
        await blob.put(IMAGE_KEY, b"png-bytes", "image/png")
        return await run(_document(), _schema(), deps)

    return asyncio.run(go())


def _models() -> object:
    from pdf_extract_core.models.config import ModelConfig, ModelSpec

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
            provider="anthropic", model_name="claude-opus-5-5", prompt_version="judge-v1"
        ),
    )


def test_audit_record_contains_every_gate_kind() -> None:
    audit = _run()
    kinds = {g.gate for g in audit.gate_decisions}
    assert {"triage", "ocr", "voting", "judge", "validation", "review"} <= kinds


def test_vendor_resolved_by_the_judge() -> None:
    audit = _run()
    vendor = decision_for_field(audit, "vendor")
    assert vendor is not None
    assert vendor.path is DecisionPath.JUDGE
    assert vendor.judge is not None
    assert vendor.final_value == "Acme Corporation"


def test_validation_gate_and_document_review_recorded() -> None:
    audit = _run()
    validation = gate_decisions_for(audit, "validation")
    assert len(validation) == 1
    assert validation[0].outcome == "failed"
    assert "sum" in validation[0].reason
    assert any(g.gate == "review" and "reviewer-7" in g.reason for g in audit.gate_decisions)


def test_every_field_has_three_votes_and_versions_are_recorded() -> None:
    audit = _run()
    for decision in audit.field_decisions:
        sources = {v.source for v in decision.votes}
        assert sources == {VoteSource.PARSER, VoteSource.LLM_A, VoteSource.LLM_B}
    assert audit.versions.python
    assert audit.versions.ocr_engine is not None
    assert audit.versions.pdf_library is not None
    assert len(audit.versions.models) == 3


def test_estimator_reconciles_with_recorded_cost_within_margin() -> None:
    audit = _run()
    assert audit.total_cost is not None and audit.total_cost > 0
    model = CostModel(
        llm_a_model="claude-sonnet-5-5",
        llm_b_model="gemini-2.5-flash",
        judge_model="claude-opus-5-5",
        voter_input_tokens=1500,
        voter_output_tokens=120,
        judge_input_tokens=1200,
        judge_output_tokens=80,
    )
    result = reconcile(model, audit, pricebook=load_price_book())
    assert result.pages == 1
    assert result.escalations == 1  # vendor went to the judge
    assert result.recorded == audit.total_cost
    assert result.within_margin is True
    assert result.sanity_ok is True
