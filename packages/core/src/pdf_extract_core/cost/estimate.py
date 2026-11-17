"""Per-document cost estimation and reconciliation against recorded cost.

The estimator implements the plan's rough model:

    cost per document ~= pages x tokens_per_page x voter_prices
                         + escalations x judge_cost_per_field

Both voters read every page (text and image), so each page costs one call per voter; each
escalated field costs one judge call. Token counts are modeled as fixed per-page (per
voter) and per-escalation (judge) averages — a :class:`CostModel` — and priced through the
shared :func:`~pdf_extract_core.pricing.compute_cost` so prices stay in the price book.

:func:`recorded_cost` sums the costs the pipeline actually recorded in an
:class:`AuditRecord`; :func:`reconcile` compares the two within a margin and flags a cost
far outside the plan's $0.005-$0.05 per 3-page sanity range.
"""

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.audit import AuditRecord, CallKind, CallUsage
from pdf_extract_core.pricing import PriceBook, compute_cost

# The plan's rough sanity range, per 3-page document.
_SANITY_LOW_PER_3PAGE = Decimal("0.005")
_SANITY_HIGH_PER_3PAGE = Decimal("0.05")
_PAGES_BASELINE = Decimal("3")

# A fixed timestamp for hypothetical (never-sent) estimate calls; cost ignores time.
_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


class CostModel(BaseModel):
    """Average token counts and model names that drive a cost estimate.

    ``*_input_tokens`` / ``*_output_tokens`` are per-call averages: each voter makes one
    call per page, the judge one call per escalated field. Model names index the price
    book; they are configuration, not prices.
    """

    model_config = ConfigDict(frozen=True)

    llm_a_model: str
    llm_b_model: str
    judge_model: str
    voter_input_tokens: int = Field(ge=0)
    voter_output_tokens: int = Field(ge=0)
    judge_input_tokens: int = Field(ge=0)
    judge_output_tokens: int = Field(ge=0)
    cached_input_tokens: int = Field(default=0, ge=0)


class Reconciliation(BaseModel):
    """The estimate, the recorded cost, and whether they agree and look sane."""

    model_config = ConfigDict(frozen=True)

    estimate: Decimal
    recorded: Decimal | None
    pages: int
    escalations: int
    ratio: Decimal | None = None
    within_margin: bool | None = None
    sanity_ok: bool = True


def _call_cost(
    model_name: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cached_tokens: int,
    pricebook: PriceBook,
    batch: bool,
) -> Decimal:
    """Price one hypothetical call, raising if the model is absent from the book."""
    usage = CallUsage(
        call_id="estimate",
        kind=CallKind.LLM_EXTRACT,
        source="estimate",
        model_name=model_name,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        timestamp=_EPOCH,
    )
    cost, _ = compute_cost(usage, pricebook, batch=batch)
    if cost is None:
        raise KeyError(f"model {model_name!r} is not in the price book")
    return cost


def estimate_document_cost(
    model: CostModel,
    *,
    pages: int,
    escalations: int,
    pricebook: PriceBook,
    batch: bool = False,
) -> Decimal:
    """Estimate one document's cost from page count and escalation count."""
    if pages < 0 or escalations < 0:
        raise ValueError("pages and escalations must be non-negative")
    per_page = _call_cost(
        model.llm_a_model,
        input_tokens=model.voter_input_tokens,
        output_tokens=model.voter_output_tokens,
        cached_tokens=model.cached_input_tokens,
        pricebook=pricebook,
        batch=batch,
    ) + _call_cost(
        model.llm_b_model,
        input_tokens=model.voter_input_tokens,
        output_tokens=model.voter_output_tokens,
        cached_tokens=model.cached_input_tokens,
        pricebook=pricebook,
        batch=batch,
    )
    per_escalation = _call_cost(
        model.judge_model,
        input_tokens=model.judge_input_tokens,
        output_tokens=model.judge_output_tokens,
        cached_tokens=model.cached_input_tokens,
        pricebook=pricebook,
        batch=batch,
    )
    return per_page * pages + per_escalation * escalations


def recorded_cost(audit: AuditRecord) -> Decimal | None:
    """The total cost the pipeline recorded, or ``None`` when nothing was priced."""
    return audit.total_cost


def recorded_cost_by_kind(audit: AuditRecord) -> dict[CallKind, Decimal]:
    """Recorded cost grouped by call kind (OCR / extract / judge)."""
    totals: dict[CallKind, Decimal] = defaultdict(lambda: Decimal("0"))
    for usage in audit.usages:
        if usage.cost is not None:
            totals[usage.kind] += usage.cost
    return dict(totals)


def count_escalations(audit: AuditRecord) -> int:
    """Number of fields that reached the judge (one judge call each)."""
    return sum(1 for usage in audit.usages if usage.kind is CallKind.LLM_JUDGE)


def count_pages(audit: AuditRecord) -> int:
    """Pages triaged in the run (one triage gate per page)."""
    return sum(1 for gate in audit.gate_decisions if gate.gate == "triage")


def sanity_flag(cost: Decimal, pages: int, *, tolerance: Decimal = Decimal("3")) -> bool:
    """Return whether ``cost`` is within the plan's sanity range for ``pages`` pages.

    The $0.005-$0.05 per-3-page band is scaled linearly by page count and widened by
    ``tolerance`` (default 3x) so only a cost *far* outside the expected range is flagged.
    ``True`` means sane; ``False`` means flag it.
    """
    if pages <= 0:
        return True
    scale = Decimal(pages) / _PAGES_BASELINE
    low = _SANITY_LOW_PER_3PAGE * scale / tolerance
    high = _SANITY_HIGH_PER_3PAGE * scale * tolerance
    return low <= cost <= high


def reconcile(
    model: CostModel,
    audit: AuditRecord,
    *,
    pricebook: PriceBook,
    margin: Decimal = Decimal("0.25"),
    batch: bool = False,
) -> Reconciliation:
    """Estimate ``audit``'s cost from its page/escalation counts and compare to recorded.

    ``within_margin`` is true when the estimate and the recorded cost are within
    ``margin`` (a fraction, default 25%) of each other. ``sanity_ok`` applies the plan's
    range to the recorded cost (or the estimate when nothing was recorded).
    """
    pages = count_pages(audit)
    escalations = count_escalations(audit)
    estimate = estimate_document_cost(
        model, pages=pages, escalations=escalations, pricebook=pricebook, batch=batch
    )
    recorded = recorded_cost(audit)
    ratio: Decimal | None = None
    within: bool | None = None
    if recorded is not None and recorded > 0:
        ratio = estimate / recorded
        within = (Decimal(1) - margin) <= ratio <= (Decimal(1) + margin)
    basis = recorded if recorded is not None else estimate
    return Reconciliation(
        estimate=estimate,
        recorded=recorded,
        pages=pages,
        escalations=escalations,
        ratio=ratio,
        within_margin=within,
        sanity_ok=sanity_flag(basis, pages),
    )
