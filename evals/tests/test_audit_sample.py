"""Tests for the periodic audit sample over run audit records."""

import asyncio

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_evals import fixtures
from pdf_extract_evals.audit_sample import sample_audit
from pdf_extract_evals.runner import run_eval


def _audits() -> tuple[AuditRecord, ...]:
    _, audits = asyncio.run(run_eval(fixtures.build_eval_set()))
    return audits


def test_sample_finds_gate_pass_pages_and_judge_fields() -> None:
    sample = sample_audit(_audits(), seed=0)
    # inv-001, inv-002, rcpt-001 are clean and fully accepted → three gate-pass pages.
    assert sample.total_gate_pass_pages == 3
    # inv-003 total and rcpt-002 total were judge-resolved.
    assert sample.total_judge_fields == 2
    judged = {(f.document_id, f.field_name) for f in sample.judge_fields}
    assert judged == {("inv-003", "total"), ("rcpt-002", "total")}


def test_sampling_is_deterministic_for_a_seed() -> None:
    audits = _audits()
    first = sample_audit(audits, seed=7)
    second = sample_audit(audits, seed=7)
    assert first == second


def test_max_caps_limit_the_drawn_items() -> None:
    sample = sample_audit(_audits(), seed=0, max_pages=1, max_judge_fields=1)
    assert len(sample.pages) == 1
    assert len(sample.judge_fields) == 1
    # Totals still report the full populations the caps were drawn from.
    assert sample.total_gate_pass_pages == 3


def test_empty_records_yield_an_empty_sample() -> None:
    sample = sample_audit((), seed=0)
    assert sample.pages == ()
    assert sample.judge_fields == ()
    assert sample.total_gate_pass_pages == 0
    assert sample.total_judge_fields == 0


def test_document_with_an_escalated_field_is_not_a_gate_pass_page() -> None:
    # inv-003 is clean but has judge/human fields, so none of its pages count as gate-passed.
    sample = sample_audit(_audits(), seed=0)
    assert all(p.document_id != "inv-003" for p in sample.pages)
