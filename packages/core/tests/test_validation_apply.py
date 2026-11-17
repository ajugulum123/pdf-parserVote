"""Applying a validation report: gate decisions plus routing failures to review."""

import asyncio
from datetime import UTC, datetime

from pdf_extract_core.models.decision import (
    DecisionPath,
    FieldDecision,
    GroundingResult,
    GroundingStatus,
    ReviewDecision,
)
from pdf_extract_core.models.document import Document, Page, document_id
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.testing.fakes import FakeReviewQueue
from pdf_extract_core.validation.apply import apply_validation
from pdf_extract_core.validation.rules import RequiredField, SumEquals, ValidationRuleSet

DOC = document_id(b"phase5 validation apply")


def _schema() -> FieldSchema:
    return FieldSchema(
        doc_type="invoice",
        fields=(
            FieldSpec(name="invoice_number", type=FieldType.STRING, critical=True),
            FieldSpec(name="subtotal", type=FieldType.CURRENCY),
            FieldSpec(name="tax", type=FieldType.CURRENCY),
            FieldSpec(name="total", type=FieldType.CURRENCY),
        ),
    )


def _document() -> Document:
    page = Page(page_number=1, image_width=10, image_height=10, dpi=72, text_layer="")
    return Document(
        document_id=DOC, client_id="c", pages=(page,), created_at=datetime(2026, 1, 1, tzinfo=UTC)
    )


def _decision(name: str, value: str | None, path: DecisionPath) -> FieldDecision:
    status = GroundingStatus.FOUND if value is not None else GroundingStatus.NOT_FOUND
    return FieldDecision(
        field_name=name,
        final_value=value,
        path=path,
        grounding=GroundingResult(status=status, snippet=value),
        votes=(Vote.value(VoteSource.LLM_A, value or "", value or ""),)
        if value is not None
        else (Vote.abstain(VoteSource.LLM_A, "none"),),
    )


def test_field_rule_sends_a_missing_field_to_review_and_marks_it_human() -> None:
    decisions = [_decision("invoice_number", None, DecisionPath.REJECTED)]
    review = FakeReviewQueue()
    review.preload(
        ReviewDecision(
            item_id=f"{DOC}:validation:invoice_number",
            reviewer_id="r1",
            chosen_value="INV-9",
            decided_at=datetime(2026, 1, 2, tzinfo=UTC),
        )
    )
    ruleset = ValidationRuleSet(by_doc_type={"invoice": (RequiredField(field="invoice_number"),)})

    out, gates = asyncio.run(
        apply_validation(_document(), decisions, _schema(), ruleset, review, page_number=1)
    )

    assert [i.field_name for i in review.enqueued] == ["invoice_number"]
    resolved = out[0]
    assert resolved.path is DecisionPath.HUMAN
    assert resolved.final_value == "INV-9"
    assert resolved.review is not None and resolved.review.reviewer_id == "r1"
    assert any(g.gate == "validation" and g.outcome == "failed" for g in gates)
    assert any(g.gate == "review" and g.outcome == "resolved" for g in gates)


def test_field_already_in_human_review_is_not_re_enqueued() -> None:
    decisions = [_decision("invoice_number", None, DecisionPath.HUMAN)]
    review = FakeReviewQueue()
    ruleset = ValidationRuleSet(by_doc_type={"invoice": (RequiredField(field="invoice_number"),)})

    out, gates = asyncio.run(
        apply_validation(_document(), decisions, _schema(), ruleset, review, page_number=1)
    )

    assert review.enqueued == []  # a human already holds it
    assert out[0].path is DecisionPath.HUMAN
    assert any(g.gate == "validation" and g.outcome == "failed" for g in gates)


def test_document_rule_enqueues_a_document_review_without_rewriting_fields() -> None:
    decisions = [
        _decision("subtotal", "100", DecisionPath.ACCEPTED),
        _decision("tax", "5", DecisionPath.ACCEPTED),
        _decision("total", "200", DecisionPath.ACCEPTED),
    ]
    rule = SumEquals(total="total", parts=("subtotal", "tax"))
    review = FakeReviewQueue()
    review.preload(
        ReviewDecision(
            item_id=f"{DOC}:validation:{rule.name}",
            reviewer_id="r2",
            chosen_value=None,
            decided_at=datetime(2026, 1, 2, tzinfo=UTC),
        )
    )
    ruleset = ValidationRuleSet(by_doc_type={"invoice": (rule,)})

    out, gates = asyncio.run(
        apply_validation(_document(), decisions, _schema(), ruleset, review, page_number=1)
    )

    assert len(review.enqueued) == 1
    assert review.enqueued[0].field_name == rule.name
    assert [d.path for d in out] == [DecisionPath.ACCEPTED] * 3  # fields untouched
    validation_gates = [g for g in gates if g.gate == "validation"]
    assert len(validation_gates) == 1
    assert validation_gates[0].field_name is None  # document scope


def test_no_rules_is_a_no_op() -> None:
    decisions = [_decision("total", "200", DecisionPath.ACCEPTED)]
    review = FakeReviewQueue()
    out, gates = asyncio.run(
        apply_validation(_document(), decisions, _schema(), ValidationRuleSet(), review)
    )
    assert gates == []
    assert out == decisions
    assert review.enqueued == []
