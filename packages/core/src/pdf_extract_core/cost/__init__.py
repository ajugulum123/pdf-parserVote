"""Cost tracking: load a dated price book and estimate/reconcile per-document cost.

Prices are data loaded from ``config/prices.yaml`` (never literals in logic). The
estimator implements the plan's rough model —
``pages x tokens_per_page x voter_prices + escalations x judge_cost_per_field`` — and
reconciles it against the cost actually recorded in an :class:`AuditRecord`, flagging a
result far outside the plan's $0.005-$0.05 per 3-page sanity range.
"""

from pdf_extract_core.cost.estimate import (
    CostModel,
    Reconciliation,
    estimate_document_cost,
    reconcile,
    recorded_cost,
    recorded_cost_by_kind,
    sanity_flag,
)
from pdf_extract_core.cost.prices import default_prices_path, load_price_book

__all__ = [
    "CostModel",
    "Reconciliation",
    "default_prices_path",
    "estimate_document_cost",
    "load_price_book",
    "reconcile",
    "recorded_cost",
    "recorded_cost_by_kind",
    "sanity_flag",
]
