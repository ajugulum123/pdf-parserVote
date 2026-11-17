"""Cost estimation, reconciliation and the sanity range."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from pdf_extract_core.cost.estimate import (
    CostModel,
    count_escalations,
    count_pages,
    estimate_document_cost,
    reconcile,
    recorded_cost,
    recorded_cost_by_kind,
    sanity_flag,
)
from pdf_extract_core.models.audit import (
    AuditRecord,
    CallKind,
    CallUsage,
    GateDecision,
    VersionInfo,
)
from pdf_extract_core.pricing import PriceBook, PriceEntry

_NOW = datetime(2026, 11, 16, tzinfo=UTC)


def _book() -> PriceBook:
    def entry(name: str, inp: str, out: str) -> PriceEntry:
        return PriceEntry(
            model_name=name,
            input_per_mtok=Decimal(inp),
            output_per_mtok=Decimal(out),
            as_of=date(2026, 11, 16),
        )

    return PriceBook(
        as_of=date(2026, 11, 16),
        batch_discount=Decimal("0.5"),
        entries=(
            entry("sonnet", "2", "10"),
            entry("flash", "0.3", "2.5"),
            entry("opus", "4", "20"),
        ),
    )


def _model() -> CostModel:
    return CostModel(
        llm_a_model="sonnet",
        llm_b_model="flash",
        judge_model="opus",
        voter_input_tokens=1_000_000,
        voter_output_tokens=0,
        judge_input_tokens=1_000_000,
        judge_output_tokens=0,
    )


def test_estimate_sums_voter_pages_and_judge_escalations() -> None:
    book = _book()
    # per page = sonnet(1M in=$2) + flash(1M in=$0.3) = $2.3; per escalation = opus 1M in = $4.
    est = estimate_document_cost(_model(), pages=2, escalations=1, pricebook=book)
    assert est == Decimal("2.3") * 2 + Decimal("4")


def test_estimate_applies_batch_discount() -> None:
    book = _book()
    full = estimate_document_cost(_model(), pages=1, escalations=0, pricebook=book)
    batched = estimate_document_cost(_model(), pages=1, escalations=0, pricebook=book, batch=True)
    assert batched == full / 2


def test_estimate_rejects_unknown_model() -> None:
    model = _model().model_copy(update={"judge_model": "ghost"})
    with pytest.raises(KeyError, match="ghost"):
        estimate_document_cost(model, pages=1, escalations=1, pricebook=_book())


def _audit(usages: tuple[CallUsage, ...], *, pages: int) -> AuditRecord:
    gates = tuple(
        GateDecision(gate="triage", outcome="clean", reason="", page_number=i + 1, timestamp=_NOW)
        for i in range(pages)
    )
    return AuditRecord(
        document_id="sha256:x",
        client_id="c",
        versions=VersionInfo(python="3.11.0"),
        gate_decisions=gates,
        usages=usages,
        started_at=_NOW,
        finished_at=_NOW,
    )


def _usage(kind: CallKind, model: str, *, inp: int, cost: str) -> CallUsage:
    return CallUsage(
        call_id=f"{kind.value}-{model}",
        kind=kind,
        source=model,
        model_name=model,
        input_tokens=inp,
        timestamp=_NOW,
        cost=Decimal(cost),
    )


def test_recorded_cost_and_by_kind() -> None:
    audit = _audit(
        (
            _usage(CallKind.LLM_EXTRACT, "sonnet", inp=1_000_000, cost="2"),
            _usage(CallKind.LLM_EXTRACT, "flash", inp=1_000_000, cost="0.3"),
            _usage(CallKind.LLM_JUDGE, "opus", inp=1_000_000, cost="4"),
        ),
        pages=1,
    )
    assert recorded_cost(audit) == Decimal("6.3")
    by_kind = recorded_cost_by_kind(audit)
    assert by_kind[CallKind.LLM_EXTRACT] == Decimal("2.3")
    assert by_kind[CallKind.LLM_JUDGE] == Decimal("4")
    assert count_pages(audit) == 1
    assert count_escalations(audit) == 1


def test_reconcile_matches_recorded_within_margin() -> None:
    # Recorded calls priced identically to the estimate's token model → ratio 1.0.
    audit = _audit(
        (
            _usage(CallKind.LLM_EXTRACT, "sonnet", inp=1_000_000, cost="2"),
            _usage(CallKind.LLM_EXTRACT, "flash", inp=1_000_000, cost="0.3"),
            _usage(CallKind.LLM_JUDGE, "opus", inp=1_000_000, cost="4"),
        ),
        pages=1,
    )
    result = reconcile(_model(), audit, pricebook=_book())
    assert result.pages == 1
    assert result.escalations == 1
    assert result.estimate == Decimal("6.3")
    assert result.recorded == Decimal("6.3")
    assert result.ratio == Decimal("1")
    assert result.within_margin is True


def test_reconcile_flags_a_big_mismatch() -> None:
    audit = _audit(
        (_usage(CallKind.LLM_EXTRACT, "sonnet", inp=1_000_000, cost="20"),),
        pages=1,
    )
    result = reconcile(_model(), audit, pricebook=_book(), margin=Decimal("0.25"))
    assert result.within_margin is False


def test_reconcile_without_recorded_cost_leaves_ratio_none() -> None:
    audit = _audit((), pages=1)
    result = reconcile(_model(), audit, pricebook=_book())
    assert result.recorded is None
    assert result.ratio is None
    assert result.within_margin is None


def test_sanity_flag_against_the_plan_range() -> None:
    # Plan range per 3 pages is $0.005-$0.05, widened 3x → roughly [0.00167, 0.15].
    assert sanity_flag(Decimal("0.02"), pages=3) is True
    assert sanity_flag(Decimal("5.00"), pages=3) is False  # far too expensive
    assert sanity_flag(Decimal("0.0000001"), pages=3) is False  # implausibly cheap
    assert sanity_flag(Decimal("0.02"), pages=0) is True  # no pages → cannot judge


def test_sanity_range_scales_with_pages() -> None:
    # Ten pages should tolerate ~10/3 the cost of three.
    assert sanity_flag(Decimal("0.1"), pages=30) is True
    assert sanity_flag(Decimal("0.1"), pages=1) is False
