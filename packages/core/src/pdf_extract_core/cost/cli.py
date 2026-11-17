"""``cost-estimate`` — estimate a document's cost, or reconcile it against a recorded run.

Two modes:

* Estimate: ``cost-estimate --pages 3 --escalations 1`` prices the plan's rough model
  (``pages x tokens_per_page x voter_prices + escalations x judge_cost_per_field``) from
  the dated price book, and flags a result far outside the plan's $0.005-$0.05 per-3-page
  range.
* Reconcile: ``cost-estimate --audit run.json`` loads a stored :class:`AuditRecord`,
  estimates from its own page and escalation counts, and prints estimate vs recorded with
  the agreement margin and the sanity flag.

Prices come only from ``config/prices.yaml`` (``--prices`` to override). Model *names* are
configuration; this CLI reads no secrets and makes no network calls.
"""

import argparse
import sys
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

from pdf_extract_core.cost.estimate import (
    CostModel,
    estimate_document_cost,
    reconcile,
    sanity_flag,
)
from pdf_extract_core.cost.prices import load_price_book
from pdf_extract_core.models.audit import AuditRecord


def _cost_model(args: argparse.Namespace) -> CostModel:
    return CostModel(
        llm_a_model=args.llm_a,
        llm_b_model=args.llm_b,
        judge_model=args.judge,
        voter_input_tokens=args.tokens_per_page,
        voter_output_tokens=args.voter_output_tokens,
        judge_input_tokens=args.judge_input_tokens,
        judge_output_tokens=args.judge_output_tokens,
    )


def _fmt(cost: Decimal | None) -> str:
    return "unpriced" if cost is None else f"${cost:.6f}"


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``cost-estimate`` console script."""
    parser = argparse.ArgumentParser(
        prog="cost-estimate", description="Estimate or reconcile per-document extraction cost."
    )
    parser.add_argument("--prices", type=Path, default=None, help="path to prices.yaml")
    parser.add_argument(
        "--audit", type=Path, default=None, help="reconcile against this AuditRecord JSON"
    )
    parser.add_argument("--pages", type=int, default=3, help="page count (estimate mode)")
    parser.add_argument("--escalations", type=int, default=0, help="judged fields (estimate mode)")
    parser.add_argument("--llm-a", default="claude-sonnet-5-5", help="voter A model name")
    parser.add_argument("--llm-b", default="gemini-2.5-flash", help="voter B model name")
    parser.add_argument("--judge", default="claude-opus-5-5", help="judge model name")
    parser.add_argument(
        "--tokens-per-page", type=int, default=1500, help="input tokens per voter call"
    )
    parser.add_argument(
        "--voter-output-tokens", type=int, default=120, help="output tokens per voter call"
    )
    parser.add_argument(
        "--judge-input-tokens", type=int, default=1200, help="input tokens per judge call"
    )
    parser.add_argument(
        "--judge-output-tokens", type=int, default=80, help="output tokens per judge call"
    )
    parser.add_argument(
        "--batch", action="store_true", help="apply the price book's batch discount"
    )
    parser.add_argument(
        "--margin", type=Decimal, default=Decimal("0.25"), help="reconcile margin fraction"
    )
    args = parser.parse_args(argv)

    try:
        pricebook = load_price_book(args.prices)
    except (OSError, ValueError) as exc:
        print(f"cost-estimate: cannot load prices: {exc}", file=sys.stderr)
        return 2

    model = _cost_model(args)

    if args.audit is not None:
        if not args.audit.is_file():
            print(f"cost-estimate: no such audit file: {args.audit}", file=sys.stderr)
            return 2
        audit = AuditRecord.model_validate_json(args.audit.read_text(encoding="utf-8"))
        result = reconcile(model, audit, pricebook=pricebook, margin=args.margin, batch=args.batch)
        print(f"pages={result.pages} escalations={result.escalations}")
        print(f"estimate: {_fmt(result.estimate)}")
        print(f"recorded: {_fmt(result.recorded)}")
        if result.ratio is not None:
            within = "within" if result.within_margin else "OUTSIDE"
            print(f"ratio (estimate/recorded): {result.ratio:.3f} — {within} ±{args.margin} margin")
        print(f"sanity: {'ok' if result.sanity_ok else 'FLAGGED (far outside plan range)'}")
        return 0 if result.sanity_ok else 1

    try:
        estimate = estimate_document_cost(
            model,
            pages=args.pages,
            escalations=args.escalations,
            pricebook=pricebook,
            batch=args.batch,
        )
    except (KeyError, ValueError) as exc:
        print(f"cost-estimate: {exc}", file=sys.stderr)
        return 2
    ok = sanity_flag(estimate, args.pages)
    print(f"pages={args.pages} escalations={args.escalations}")
    print(f"estimate: {_fmt(estimate)}")
    print(f"sanity: {'ok' if ok else 'FLAGGED (far outside plan range)'}")
    return 0 if ok else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
