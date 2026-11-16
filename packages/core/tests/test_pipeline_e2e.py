"""Toy end-to-end run: a document through the stubbed pipeline with fake adapters.

This is the Phase 1 Done-when proof. The fakes are wired so the three decision paths all
occur — one field accepted, one resolved by the judge, one sent to a human — and the run
produces a complete AuditRecord.
"""

import asyncio
from datetime import UTC, datetime

import pytest

from pdf_extract_core.adapters.llm import TokenUsage
from pdf_extract_core.models.audit import AuditRecord, CallKind, ComponentVersion
from pdf_extract_core.models.decision import DecisionPath
from pdf_extract_core.models.document import Document, Page, TriageBand, TriageResult, document_id
from pdf_extract_core.pipeline import PipelineDeps, run
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)

IMAGE_KEY = "docs/acme/page-1.png"
DOC_ID = document_id(b"%PDF toy invoice")


def _document() -> Document:
    page = Page(
        page_number=1,
        image_key=IMAGE_KEY,
        image_width=1700,
        image_height=2200,
        dpi=200,
        text_layer="Invoice INV-42 Total: $1,250.00 dated 2026-01-15",
        ocr=None,  # forces the pipeline to run the OCR adapter
        triage=TriageResult(band=TriageBand.MESSY, score=0.8, reason="toy"),
    )
    return Document(
        document_id=DOC_ID,
        client_id="client-acme",
        pdf_key="docs/acme/original.pdf",
        pages=(page,),
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
    )


def _deps(blob: FakeBlobStore, record: FakeRecordStore, review: FakeReviewQueue) -> PipelineDeps:
    usage = TokenUsage(input_tokens=1200, output_tokens=60)
    llm_a = FakeLlmProvider(
        role="llm_a",
        provider="anthropic",
        model_name="claude-sonnet-5-5",
        values={"invoice_number": "INV-42", "total": "$1,250.00", "notes": "see attached"},
        usage=usage,
    )
    llm_b = FakeLlmProvider(
        role="llm_b",
        provider="google",
        model_name="gemini-sample",
        values={"invoice_number": "INV-42", "total": "$1,299.00", "notes": "refer to attachment"},
        usage=usage,
    )
    judge = FakeLlmProvider(
        role="judge",
        provider="anthropic",
        model_name="claude-opus-5-5",
        judge_accepts=["$1,250.00"],
        usage=usage,
    )
    return PipelineDeps(
        ocr=FakeOcrEngine(),
        llm_a=llm_a,
        llm_b=llm_b,
        judge=judge,
        blob=blob,
        record=record,
        review=review,
        pricebook=samples.make_price_book(),
        models=samples.make_model_config(),
        pdf_library=ComponentVersion(name="pymupdf", version="1.24.0"),
    )


def _run() -> tuple[AuditRecord, FakeBlobStore, FakeRecordStore, FakeReviewQueue]:
    document = _document()
    blob = FakeBlobStore()
    record = FakeRecordStore()
    review = FakeReviewQueue()
    review.preload(samples.make_review_decision(f"{DOC_ID}:notes"))
    deps = _deps(blob, record, review)

    async def go() -> AuditRecord:
        await blob.put(IMAGE_KEY, b"fake-png-bytes", "image/png")
        schema = samples.make_schema()
        return await run(document, schema, deps)

    audit = asyncio.run(go())
    return audit, blob, record, review


def test_pipeline_produces_audit_record() -> None:
    audit, _, _, _ = _run()
    assert isinstance(audit, AuditRecord)
    assert audit.document_id == DOC_ID
    assert audit.client_id == "client-acme"
    assert audit.finished_at >= audit.started_at


def test_every_field_decided() -> None:
    audit, _, _, _ = _run()
    paths = {d.field_name: d.path for d in audit.field_decisions}
    assert paths == {
        "invoice_number": DecisionPath.ACCEPTED,
        "total": DecisionPath.JUDGE,
        "notes": DecisionPath.HUMAN,
    }


def test_accepted_field_is_grounded() -> None:
    audit, _, _, _ = _run()
    invoice = next(d for d in audit.field_decisions if d.field_name == "invoice_number")
    assert invoice.final_value == "inv-42"
    assert invoice.grounding.found is True
    assert len(invoice.votes) == 3


def test_judge_resolved_field() -> None:
    audit, _, _, _ = _run()
    total = next(d for d in audit.field_decisions if d.field_name == "total")
    assert total.final_value == "$1,250.00"
    assert total.judge is not None
    assert total.judge.chosen_value == "$1,250.00"
    assert total.grounding.found is True


def test_human_resolved_field() -> None:
    audit, _, _, review = _run()
    notes = next(d for d in audit.field_decisions if d.field_name == "notes")
    assert notes.review is not None
    assert notes.final_value == notes.review.chosen_value
    assert [item.field_name for item in review.enqueued] == ["notes"]


def test_gate_decisions_recorded() -> None:
    audit, _, _, _ = _run()
    gates = {g.gate for g in audit.gate_decisions}
    assert {"triage", "ocr", "voting", "judge", "review"} <= gates


def test_versions_captured() -> None:
    audit, _, _, _ = _run()
    assert audit.versions.ocr_engine is not None
    assert audit.versions.ocr_engine.name == "fake-ocr"
    assert audit.versions.pdf_library is not None
    roles = {m.role for m in audit.versions.models}
    assert roles == {"llm_a", "llm_b", "judge"}


def test_usage_and_cost_recorded() -> None:
    audit, _, _, _ = _run()
    kinds = [u.kind for u in audit.usages]
    assert CallKind.OCR in kinds
    assert kinds.count(CallKind.LLM_EXTRACT) == 2
    assert CallKind.LLM_JUDGE in kinds
    extract_costs = [u.cost for u in audit.usages if u.kind is CallKind.LLM_EXTRACT]
    assert all(c is not None for c in extract_costs)
    assert audit.total_cost is not None
    assert audit.total_cost > 0


def test_ocr_ran_and_stored() -> None:
    _, blob, _, _ = _run()
    assert asyncio.run(blob.exists(f"{IMAGE_KEY}.ocr.json")) is True


def test_record_store_persisted() -> None:
    audit, _, record, _ = _run()
    assert asyncio.run(record.get_audit_record(DOC_ID)) == audit
    stored_doc = asyncio.run(record.get_document(DOC_ID))
    assert stored_doc is not None
    assert stored_doc.pages[0].ocr is not None  # OCR result merged back onto the page


@pytest.mark.parametrize("field", ["invoice_number", "total", "notes"])
def test_all_fields_present(field: str) -> None:
    audit, _, _, _ = _run()
    assert any(d.field_name == field for d in audit.field_decisions)
