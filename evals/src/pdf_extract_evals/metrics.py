"""Pure aggregation of a run's per-field outcomes into report-ready metrics.

The runner produces one :class:`FieldEval` per (document, field) and one :class:`DocEval`
per document; everything here is a pure function over those records, so the numbers are
testable without running the pipeline. Accuracy is measured on the **normalized** value
(the same canonicalization the voting gate uses), so "$1,250.00" and "1250.00" count as a
match. The single-model **baseline** is carried per field alongside the pipeline result,
so the summary can report both side by side.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from pdf_extract_core.models.decision import DecisionPath

_ESCALATED = frozenset({DecisionPath.JUDGE, DecisionPath.HUMAN})


class FieldEval(BaseModel):
    """The outcome for one field of one document: pipeline vs ground truth vs baseline."""

    model_config = ConfigDict(frozen=True)

    doc_id: str
    doc_type: str
    field_name: str
    critical: bool
    expected: str | None
    predicted: str | None
    path: DecisionPath
    correct: bool
    baseline_predicted: str | None
    baseline_correct: bool


class DocEval(BaseModel):
    """The outcome for one document: its field evaluations and recorded cost."""

    model_config = ConfigDict(frozen=True)

    doc_id: str
    doc_type: str
    cost: Decimal | None
    fields: tuple[FieldEval, ...]


class Rate(BaseModel):
    """A count-over-total rate, kept with its parts so a report can show ``k/n``."""

    model_config = ConfigDict(frozen=True)

    count: int
    total: int

    @property
    def value(self) -> float:
        return self.count / self.total if self.total else 0.0


def _rate(count: int, total: int) -> Rate:
    return Rate(count=count, total=total)


def _accuracy(fields: list[FieldEval], *, baseline: bool = False) -> Rate:
    correct = sum(1 for f in fields if (f.baseline_correct if baseline else f.correct))
    return _rate(correct, len(fields))


class RunSummary(BaseModel):
    """Every aggregate a run report shows, computed once from the per-field records."""

    model_config = ConfigDict(frozen=True)

    document_count: int
    field_count: int
    overall_accuracy: Rate
    baseline_accuracy: Rate
    accuracy_by_field: dict[str, Rate]
    accuracy_by_doc_type: dict[str, Rate]
    escalation_rate: Rate
    human_review_rate: Rate
    mean_cost_per_doc: Decimal | None
    total_cost: Decimal | None
    priced_doc_count: int


def _mean_cost(docs: list[DocEval]) -> tuple[Decimal | None, Decimal | None, int]:
    priced = [d.cost for d in docs if d.cost is not None]
    if not priced:
        return None, None, 0
    total = sum(priced, Decimal("0"))
    return total / Decimal(len(priced)), total, len(priced)


class RunReport(BaseModel):
    """The documents a run evaluated; :meth:`summary` derives every metric."""

    model_config = ConfigDict(frozen=True)

    documents: tuple[DocEval, ...]

    @property
    def all_fields(self) -> list[FieldEval]:
        return [f for doc in self.documents for f in doc.fields]

    def summary(self) -> RunSummary:
        fields = self.all_fields
        by_field: dict[str, list[FieldEval]] = {}
        by_type: dict[str, list[FieldEval]] = {}
        for field in fields:
            by_field.setdefault(field.field_name, []).append(field)
            by_type.setdefault(field.doc_type, []).append(field)
        mean_cost, total_cost, priced = _mean_cost(list(self.documents))
        return RunSummary(
            document_count=len(self.documents),
            field_count=len(fields),
            overall_accuracy=_accuracy(fields),
            baseline_accuracy=_accuracy(fields, baseline=True),
            accuracy_by_field={name: _accuracy(fs) for name, fs in by_field.items()},
            accuracy_by_doc_type={dt: _accuracy(fs) for dt, fs in by_type.items()},
            escalation_rate=_rate(sum(1 for f in fields if f.path in _ESCALATED), len(fields)),
            human_review_rate=_rate(
                sum(1 for f in fields if f.path is DecisionPath.HUMAN), len(fields)
            ),
            mean_cost_per_doc=mean_cost,
            total_cost=total_cost,
            priced_doc_count=priced,
        )
