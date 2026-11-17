"""Tests for the pure metric aggregation over per-field records."""

from decimal import Decimal

from pdf_extract_core.models.decision import DecisionPath
from pdf_extract_evals.metrics import DocEval, FieldEval, Rate, RunReport


def _field(
    *,
    doc_id: str = "d",
    doc_type: str = "invoice",
    name: str = "total",
    path: DecisionPath = DecisionPath.ACCEPTED,
    correct: bool = True,
    baseline_correct: bool = True,
) -> FieldEval:
    return FieldEval(
        doc_id=doc_id,
        doc_type=doc_type,
        field_name=name,
        critical=True,
        expected="x",
        predicted="x" if correct else "y",
        path=path,
        correct=correct,
        baseline_predicted="x" if baseline_correct else "y",
        baseline_correct=baseline_correct,
    )


def test_rate_value_handles_zero_total() -> None:
    assert Rate(count=0, total=0).value == 0.0
    assert Rate(count=1, total=4).value == 0.25


def test_summary_counts_accuracy_escalation_and_human() -> None:
    doc1 = DocEval(
        doc_id="d1",
        doc_type="invoice",
        cost=Decimal("0.01"),
        fields=(
            _field(doc_id="d1", name="a"),
            _field(
                doc_id="d1", name="b", path=DecisionPath.JUDGE, correct=True, baseline_correct=False
            ),
            _field(
                doc_id="d1",
                name="c",
                path=DecisionPath.HUMAN,
                correct=False,
                baseline_correct=False,
            ),
        ),
    )
    doc2 = DocEval(
        doc_id="d2",
        doc_type="receipt",
        cost=Decimal("0.03"),
        fields=(_field(doc_id="d2", doc_type="receipt", name="a"),),
    )
    s = RunReport(documents=(doc1, doc2)).summary()
    assert s.document_count == 2
    assert s.field_count == 4
    assert (s.overall_accuracy.count, s.overall_accuracy.total) == (3, 4)
    assert (s.baseline_accuracy.count, s.baseline_accuracy.total) == (2, 4)
    # judge + human both count as escalated; only human counts as human-review.
    assert (s.escalation_rate.count, s.escalation_rate.total) == (2, 4)
    assert (s.human_review_rate.count, s.human_review_rate.total) == (1, 4)
    assert s.accuracy_by_doc_type["receipt"].count == 1
    assert s.accuracy_by_field["b"].total == 1


def test_mean_cost_ignores_unpriced_documents() -> None:
    priced = DocEval(doc_id="p", doc_type="invoice", cost=Decimal("0.02"), fields=(_field(),))
    unpriced = DocEval(doc_id="u", doc_type="invoice", cost=None, fields=(_field(),))
    s = RunReport(documents=(priced, unpriced)).summary()
    assert s.mean_cost_per_doc == Decimal("0.02")
    assert s.total_cost == Decimal("0.02")
    assert s.priced_doc_count == 1


def test_mean_cost_is_none_when_nothing_priced() -> None:
    s = RunReport(
        documents=(DocEval(doc_id="u", doc_type="invoice", cost=None, fields=(_field(),)),)
    ).summary()
    assert s.mean_cost_per_doc is None
    assert s.total_cost is None


def test_accuracy_by_field_groups_across_documents() -> None:
    doc1 = DocEval(
        doc_id="d1",
        doc_type="invoice",
        cost=None,
        fields=(_field(doc_id="d1", name="total", correct=True),),
    )
    doc2 = DocEval(
        doc_id="d2",
        doc_type="invoice",
        cost=None,
        fields=(_field(doc_id="d2", name="total", correct=False),),
    )
    s = RunReport(documents=(doc1, doc2)).summary()
    assert s.accuracy_by_field["total"].total == 2
    assert s.accuracy_by_field["total"].count == 1


def test_all_fields_flattens_documents() -> None:
    doc = DocEval(
        doc_id="d",
        doc_type="invoice",
        cost=None,
        fields=(_field(name="a"), _field(name="b")),
    )
    assert len(RunReport(documents=(doc,)).all_fields) == 2
