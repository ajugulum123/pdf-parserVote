"""End-to-end tests of the eval runner against the real pipeline (fake providers)."""

import asyncio

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import DecisionPath
from pdf_extract_evals import fixtures
from pdf_extract_evals.metrics import RunReport
from pdf_extract_evals.runner import run_eval


def _run() -> tuple[RunReport, tuple[AuditRecord, ...]]:
    return asyncio.run(run_eval(fixtures.build_eval_set()))


def test_pipeline_is_perfect_on_the_fixture_set() -> None:
    report, _ = _run()
    s = report.summary()
    assert s.overall_accuracy.count == s.overall_accuracy.total == s.field_count
    assert s.document_count == 5


def test_pipeline_beats_single_model_baseline() -> None:
    report, _ = _run()
    s = report.summary()
    # The three escalated fields (inv-003 total+date, rcpt-002 total) are exactly where the
    # single-model baseline is wrong, so the pipeline strictly beats it.
    assert s.overall_accuracy.count > s.baseline_accuracy.count
    assert s.baseline_accuracy.count == s.field_count - 3


def test_escalation_and_human_rates_match_the_fixtures() -> None:
    report, _ = _run()
    s = report.summary()
    assert s.escalation_rate.count == 3  # two judge-accepts + one judge→human
    assert s.human_review_rate.count == 1


def test_decision_paths_are_as_designed() -> None:
    report, _ = _run()
    paths = {(d.doc_id, f.field_name): f.path for d in report.documents for f in d.fields}
    assert paths[("inv-003", "total")] is DecisionPath.JUDGE
    assert paths[("inv-003", "date")] is DecisionPath.HUMAN
    assert paths[("rcpt-002", "total")] is DecisionPath.JUDGE
    assert paths[("inv-001", "invoice_number")] is DecisionPath.ACCEPTED


def test_cost_per_document_is_priced_from_the_real_book() -> None:
    report, _ = _run()
    s = report.summary()
    assert s.priced_doc_count == s.document_count
    assert s.mean_cost_per_doc is not None and s.mean_cost_per_doc > 0
    # The plan's sanity band is ~$0.005-$0.05 for a 3-page doc; single-page fixtures sit at
    # or just under the low end, so a loose upper bound guards against a pricing blow-up.
    assert s.mean_cost_per_doc < 1


def test_each_document_has_a_positive_recorded_cost() -> None:
    report, _ = _run()
    for doc in report.documents:
        assert doc.cost is not None and doc.cost > 0


def test_per_doc_type_accuracy_covers_both_types() -> None:
    report, _ = _run()
    by_type = report.summary().accuracy_by_doc_type
    assert set(by_type) == {"invoice", "receipt"}
    assert by_type["invoice"].total == 12
    assert by_type["receipt"].total == 6
