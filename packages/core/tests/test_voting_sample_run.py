"""Phase-3 Done-when proof: a full run on a sample invoice with the real voting gate.

A wired deterministic parser (the shipped :class:`InvoiceParser`) plus two fake LLM voters
with realistic canned answers drive every voting outcome: fields accepted on parser+LLM
agreement, a field accepted while logging the second voter's miss, a field escalated and
resolved by the (stubbed) judge, and a field escalated to human review. Every stored
decision carries grounding evidence or a recorded escalation.
"""

import asyncio
from datetime import UTC, datetime

from pdf_extract_core.models.audit import AuditRecord, ComponentVersion
from pdf_extract_core.models.decision import DecisionPath
from pdf_extract_core.models.document import (
    Document,
    Page,
    TriageBand,
    TriageResult,
    document_id,
)
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType, Normalization
from pdf_extract_core.models.vote import VoteSource
from pdf_extract_core.parsers import InvoiceParser
from pdf_extract_core.pipeline import PipelineDeps, run
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)
from pdf_extract_core.voting.metrics import is_parser_outvoted

DOC_ID = document_id(b"sample invoice phase 3")
IMAGE_KEY = "docs/sample/page-1.png"

TEXT = (
    "Invoice INV-42\n"
    "Date: 2026-01-15\n"
    "Total Due: $1,250.00\n"
    "Vendor: Acme Corporation\n"
    "Notes: payment terms apply"
)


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
                name="total",
                type=FieldType.CURRENCY,
                normalization=Normalization.CURRENCY,
                critical=True,
            ),
            FieldSpec(
                name="date",
                type=FieldType.DATE,
                normalization=Normalization.ISO_DATE,
                critical=True,
            ),
            FieldSpec(
                name="vendor",
                type=FieldType.STRING,
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
            FieldSpec(
                name="notes",
                type=FieldType.STRING,
                normalization=Normalization.TRIM_CASEFOLD,
                critical=False,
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
        ocr=None,  # forces the OCR adapter to run on this messy page
        triage=TriageResult(band=TriageBand.MESSY, score=0.7, reason="sample"),
    )
    return Document(
        document_id=DOC_ID,
        client_id="client-acme",
        pdf_key="docs/sample/original.pdf",
        pages=(page,),
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
    )


def _run() -> tuple[AuditRecord, FakeReviewQueue]:
    llm_a = FakeLlmProvider(
        role="llm_a",
        provider="anthropic",
        model_name="claude-sonnet-5-5",
        values={
            "invoice_number": "INV-42",
            "total": "$1,250.00",
            "date": "2026-01-15",
            "vendor": "Acme Corporation",
            "notes": "thirty days net",
        },
    )
    llm_b = FakeLlmProvider(
        role="llm_b",
        provider="google",
        model_name="gemini-sample",
        values={
            "invoice_number": "INV-42",
            "total": "$1,299.00",  # disagrees with parser+A → accepted, B's miss logged
            "date": "2026-01-15",
            "vendor": "Acme Corp Inc",  # disagrees with A → critical escalation to judge
            "notes": "due in 30 days",  # disagrees, ungrounded → human
        },
    )
    judge = FakeLlmProvider(
        role="judge",
        provider="anthropic",
        model_name="claude-opus-5-5",
        judge_accepts=["Acme Corporation"],  # grounded; picks the vendor
    )
    blob = FakeBlobStore()
    record = FakeRecordStore()
    review = FakeReviewQueue()
    review.preload(
        samples.make_review_decision(f"{DOC_ID}:notes").model_copy(
            update={"chosen_value": "payment terms apply"}
        )
    )
    deps = PipelineDeps(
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
        parser=InvoiceParser(),
    )

    async def go() -> AuditRecord:
        await blob.put(IMAGE_KEY, b"png", "image/png")
        return await run(_document(), _schema(), deps)

    return asyncio.run(go()), review


def test_sample_run_exercises_all_paths() -> None:
    audit, _ = _run()
    paths = {d.field_name: d.path for d in audit.field_decisions}
    assert paths == {
        "invoice_number": DecisionPath.ACCEPTED,
        "total": DecisionPath.ACCEPTED,
        "date": DecisionPath.ACCEPTED,
        "vendor": DecisionPath.JUDGE,
        "notes": DecisionPath.HUMAN,
    }


def test_accepted_fields_carry_grounding_evidence() -> None:
    audit, _ = _run()
    by_name = {d.field_name: d for d in audit.field_decisions}
    assert by_name["invoice_number"].final_value == "inv-42"
    assert by_name["invoice_number"].grounding.found is True
    total = by_name["total"]
    assert total.final_value == "1250"
    assert total.grounding.found is True
    assert total.grounding.bbox is not None  # grounded to an OCR word with a box


def test_second_voter_miss_is_logged() -> None:
    audit, _ = _run()
    misses = [
        g
        for g in audit.gate_decisions
        if g.gate == "voting" and g.outcome == "logged_miss" and g.field_name == "total"
    ]
    assert len(misses) == 1
    assert "llm_b" in misses[0].reason


def test_judge_resolved_vendor_is_grounded() -> None:
    audit, _ = _run()
    vendor = next(d for d in audit.field_decisions if d.field_name == "vendor")
    assert vendor.judge is not None
    assert vendor.final_value == "Acme Corporation"
    assert vendor.grounding.found is True


def test_human_resolved_notes() -> None:
    audit, review = _run()
    notes = next(d for d in audit.field_decisions if d.field_name == "notes")
    assert notes.review is not None
    assert notes.final_value == notes.review.chosen_value
    assert [i.field_name for i in review.enqueued] == ["notes"]


def test_votes_recorded_for_every_field() -> None:
    audit, _ = _run()
    for decision in audit.field_decisions:
        sources = {v.source for v in decision.votes}
        assert sources == {VoteSource.PARSER, VoteSource.LLM_A, VoteSource.LLM_B}


def test_no_parser_outvoted_in_this_sample() -> None:
    # The parser agrees with at least one LLM on every field it voted, so the
    # "parser X, both LLMs Y" signal never fires here.
    audit, _ = _run()
    assert not any(is_parser_outvoted(d.votes) for d in audit.field_decisions)
