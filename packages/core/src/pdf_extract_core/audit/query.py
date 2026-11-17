"""Pure query helpers over a stored :class:`AuditRecord`.

The record carries the whole evidence trail; these functions slice it by field, by
decision path and by call kind without mutating it, so a store can answer "what happened
to field X", "which fields did the judge resolve" and "what did the LLM calls cost".
"""

from collections import defaultdict
from decimal import Decimal

from pdf_extract_core.models.audit import AuditRecord, CallKind, CallUsage, GateDecision
from pdf_extract_core.models.decision import DecisionPath, FieldDecision


def decision_for_field(audit: AuditRecord, field_name: str) -> FieldDecision | None:
    """The settled decision for one field, or ``None`` if the field was not decided."""
    for decision in audit.field_decisions:
        if decision.field_name == field_name:
            return decision
    return None


def decisions_by_path(audit: AuditRecord, path: DecisionPath) -> tuple[FieldDecision, ...]:
    """Every field decision that was reached by the given decision path."""
    return tuple(d for d in audit.field_decisions if d.path is path)


def gates_for_field(audit: AuditRecord, field_name: str) -> tuple[GateDecision, ...]:
    """Every gate decision recorded for one field, in order."""
    return tuple(g for g in audit.gate_decisions if g.field_name == field_name)


def gate_decisions_for(audit: AuditRecord, gate: str) -> tuple[GateDecision, ...]:
    """Every decision made by one named gate (e.g. ``"voting"``, ``"validation"``)."""
    return tuple(g for g in audit.gate_decisions if g.gate == gate)


def usages_by_kind(audit: AuditRecord, kind: CallKind) -> tuple[CallUsage, ...]:
    """Every call usage of one kind (OCR / extract / judge)."""
    return tuple(u for u in audit.usages if u.kind is kind)


def total_cost_by_kind(audit: AuditRecord) -> dict[CallKind, Decimal]:
    """Summed known cost per call kind; unpriced calls are skipped."""
    totals: dict[CallKind, Decimal] = defaultdict(lambda: Decimal("0"))
    for usage in audit.usages:
        if usage.cost is not None:
            totals[usage.kind] += usage.cost
    return dict(totals)
