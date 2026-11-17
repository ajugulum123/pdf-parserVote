"""Tests for the Markdown report renderers and writers."""

import asyncio
from pathlib import Path

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_evals import fixtures, report
from pdf_extract_evals.audit_sample import sample_audit
from pdf_extract_evals.calibration import calibrate
from pdf_extract_evals.metrics import RunReport
from pdf_extract_evals.runner import run_eval


def _run() -> tuple[RunReport, tuple[AuditRecord, ...]]:
    return asyncio.run(run_eval(fixtures.build_eval_set()))


def test_run_report_markdown_has_headline_and_baseline() -> None:
    run_report, _ = _run()
    text = report.render_run_report(run_report)
    assert "# Extraction eval report" in text
    assert "single-model baseline" in text
    assert "Escalation rate" in text
    assert "inv-003" in text  # per-document detail row


def test_calibration_report_markdown_marks_recommendation() -> None:
    cal = calibrate(fixtures.build_labeled_pages(), fixtures_root=fixtures.TRIAGE_FIXTURES_DIR)
    text = report.render_calibration_report(cal)
    assert "Recommended messy threshold" in text
    assert "⟵ recommended" in text
    assert "false-clean" in text


def test_audit_sample_markdown_lists_both_populations() -> None:
    _, audits = _run()
    text = report.render_audit_sample(sample_audit(audits, seed=0))
    assert "passed every gate" in text
    assert "judge resolved" in text


def test_writers_create_files(tmp_path: Path) -> None:
    run_report, audits = _run()
    cal = calibrate(fixtures.build_labeled_pages(), fixtures_root=fixtures.TRIAGE_FIXTURES_DIR)
    p1 = report.write_run_report(run_report, tmp_path)
    p2 = report.write_calibration_report(cal, tmp_path)
    p3 = report.write_audit_sample(sample_audit(audits, seed=0), tmp_path)
    assert p1.is_file() and p2.is_file() and p3.is_file()
    assert p1.name == "run_report.md"


def test_cost_formatting_handles_unpriced() -> None:
    from decimal import Decimal

    from pdf_extract_evals.metrics import Rate
    from pdf_extract_evals.report import _cost, _pct

    assert _cost(None) == "n/a"
    assert _cost(Decimal("0.00482")) == "$0.00482"
    assert _pct(Rate(count=1, total=4)) == "1/4 (25.0%)"
    assert _pct(Rate(count=0, total=0)) == "0/0 (0.0%)"


def test_audit_sample_markdown_shows_none_rows_when_empty() -> None:
    from pdf_extract_evals.audit_sample import AuditSample

    empty = AuditSample(
        seed=0, pages=(), judge_fields=(), total_gate_pass_pages=0, total_judge_fields=0
    )
    text = report.render_audit_sample(empty)
    assert "_(none)_" in text


def test_run_report_lists_every_document_and_doc_type() -> None:
    run_report, _ = _run()
    text = report.render_run_report(run_report)
    for doc in run_report.documents:
        assert doc.doc_id in text
    assert "invoice" in text and "receipt" in text
