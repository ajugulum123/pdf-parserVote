"""Querying a stored AuditRecord by field, decision path and call kind."""

from decimal import Decimal

from pdf_extract_core.audit import (
    decision_for_field,
    decisions_by_path,
    gate_decisions_for,
    gates_for_field,
    total_cost_by_kind,
    usages_by_kind,
)
from pdf_extract_core.models.audit import CallKind
from pdf_extract_core.models.decision import DecisionPath
from pdf_extract_core.testing import samples


def test_decision_for_field() -> None:
    audit = samples.make_audit_record()
    found = decision_for_field(audit, "invoice_number")
    assert found is not None and found.field_name == "invoice_number"
    assert decision_for_field(audit, "absent") is None


def test_decisions_by_path() -> None:
    audit = samples.make_audit_record()
    accepted = decisions_by_path(audit, DecisionPath.ACCEPTED)
    assert [d.field_name for d in accepted] == ["invoice_number"]
    assert decisions_by_path(audit, DecisionPath.HUMAN) == ()


def test_gate_queries() -> None:
    audit = samples.make_audit_record()
    assert len(gate_decisions_for(audit, "triage")) == 1
    assert gate_decisions_for(audit, "nope") == ()
    # The sample's only gate is a page-level triage gate (no field_name).
    assert gates_for_field(audit, "invoice_number") == ()


def test_usage_and_cost_queries() -> None:
    audit = samples.make_audit_record()
    extract_usages = usages_by_kind(audit, CallKind.LLM_EXTRACT)
    assert len(extract_usages) == 1
    assert usages_by_kind(audit, CallKind.OCR) == ()
    totals = total_cost_by_kind(audit)
    assert totals[CallKind.LLM_EXTRACT] == Decimal("0.0048")
