"""Apply a validation report: record gate decisions and route failures to review.

This is the one place validation touches the review queue, kept out of ``pipeline.py`` so
the pipeline change stays a single call. For each violation it appends a ``validation``
gate decision carrying the rule's message. A field-scoped failure sends that field to the
review queue (unless a human already holds it) and, once the reviewer returns, rewrites the
field's decision onto the ``human`` path. A document-scoped failure enqueues a
document-level review item and records the reviewer's resolution as a gate decision; the
document stays pending until that review returns.
"""

from collections.abc import Sequence
from datetime import UTC, datetime

from pdf_extract_core.adapters.review import ReviewItem, ReviewQueue
from pdf_extract_core.models.audit import GateDecision
from pdf_extract_core.models.decision import (
    DecisionPath,
    FieldDecision,
    GroundingResult,
    GroundingStatus,
)
from pdf_extract_core.models.document import Document
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_core.validation.rules import (
    RuleScope,
    ValidationRuleSet,
    Violation,
    validate,
)


def _now() -> datetime:
    return datetime.now(UTC)


def _gate(reason: str, field_name: str | None, page_number: int | None) -> GateDecision:
    return GateDecision(
        gate="validation",
        outcome="failed",
        reason=reason,
        field_name=field_name,
        page_number=page_number,
        timestamp=_now(),
    )


async def apply_validation(
    document: Document,
    decisions: Sequence[FieldDecision],
    schema: FieldSchema,
    ruleset: ValidationRuleSet,
    review: ReviewQueue,
    *,
    page_number: int | None = None,
) -> tuple[list[FieldDecision], list[GateDecision]]:
    """Validate ``decisions`` and route any failures to review.

    Returns the (possibly rewritten) decisions in their original order and the new gate
    decisions to append to the audit record. With no configured rules this is a no-op.
    """
    values = {d.field_name: d.final_value for d in decisions}
    report = validate(schema.doc_type, values, schema, ruleset)
    by_name = {d.field_name: d for d in decisions}
    gates: list[GateDecision] = []
    reviewed: set[str] = set()

    for violation in report.violations:
        if violation.scope is RuleScope.FIELD:
            field = violation.fields[0]
            gates.append(_gate(f"{violation.rule}: {violation.message}", field, page_number))
            await _review_field(
                document, field, violation, by_name, review, reviewed, gates, page_number
            )
        else:
            gates.append(_gate(f"{violation.rule}: {violation.message}", None, page_number))
            await _review_document(document, violation, values, review, gates, page_number)

    ordered = [by_name[d.field_name] for d in decisions]
    return ordered, gates


async def _review_field(
    document: Document,
    field: str,
    violation: Violation,
    by_name: dict[str, FieldDecision],
    review: ReviewQueue,
    reviewed: set[str],
    gates: list[GateDecision],
    page_number: int | None,
) -> None:
    current = by_name.get(field)
    if current is None or field in reviewed:
        return
    if current.path is DecisionPath.HUMAN:
        return  # a human already holds this field; the gate decision above records the failure
    reviewed.add(field)
    item = ReviewItem(
        item_id=f"{document.document_id}:validation:{field}",
        document_id=document.document_id,
        field_name=field,
        candidates=(current.final_value,) if current.final_value is not None else (),
        page_number=page_number,
    )
    await review.enqueue(item)
    decision = await review.await_decision(item.item_id)
    gates.append(
        GateDecision(
            gate="review",
            outcome="resolved",
            reason=f"reviewer {decision.reviewer_id} (validation: {violation.rule})",
            field_name=field,
            page_number=page_number,
            timestamp=_now(),
        )
    )
    grounding = (
        current.grounding
        if decision.chosen_value == current.final_value
        else GroundingResult(status=GroundingStatus.NOT_FOUND)
    )
    by_name[field] = current.model_copy(
        update={
            "final_value": decision.chosen_value,
            "path": DecisionPath.HUMAN,
            "grounding": grounding,
            "review": decision,
        }
    )


async def _review_document(
    document: Document,
    violation: Violation,
    values: dict[str, str | None],
    review: ReviewQueue,
    gates: list[GateDecision],
    page_number: int | None,
) -> None:
    item = ReviewItem(
        item_id=f"{document.document_id}:validation:{violation.rule}",
        document_id=document.document_id,
        field_name=violation.rule,
        candidates=tuple(f"{name}={values[name]}" for name in violation.fields if name in values),
        page_number=page_number,
    )
    await review.enqueue(item)
    decision = await review.await_decision(item.item_id)
    gates.append(
        GateDecision(
            gate="review",
            outcome="resolved",
            reason=f"reviewer {decision.reviewer_id} (validation: {violation.rule})",
            field_name=None,
            page_number=page_number,
            timestamp=_now(),
        )
    )
