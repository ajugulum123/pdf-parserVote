from datetime import UTC, date, datetime
from decimal import Decimal

from pdf_extract_core.models.audit import CallKind, CallUsage
from pdf_extract_core.pricing import PriceBook, PriceEntry, compute_cost
from pdf_extract_core.testing import samples


def _usage(model_name: str | None, *, inp: int = 1_000_000, out: int = 1_000_000) -> CallUsage:
    return CallUsage(
        call_id="c",
        kind=CallKind.LLM_EXTRACT,
        source="llm_a",
        model_name=model_name,
        input_tokens=inp,
        output_tokens=out,
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_cost_per_million_tokens() -> None:
    book = samples.make_price_book()
    cost, as_of = compute_cost(_usage("claude-sonnet-5-5"), book)
    # 1M input @ $3 + 1M output @ $15 = $18.
    assert cost == Decimal("18")
    assert as_of == "2026-01-01"


def test_cost_scales_with_token_counts() -> None:
    book = samples.make_price_book()
    cost, _ = compute_cost(_usage("gemini-sample", inp=500_000, out=0), book)
    # 0.5M input @ $1 = $0.50.
    assert cost == Decimal("0.5")


def test_unknown_model_is_unpriced() -> None:
    book = samples.make_price_book()
    assert compute_cost(_usage("not-in-book"), book) == (None, None)


def test_missing_model_name_is_unpriced() -> None:
    book = samples.make_price_book()
    assert compute_cost(_usage(None), book) == (None, None)


def test_price_book_get() -> None:
    book = PriceBook(
        as_of=date(2026, 1, 1),
        entries=(
            PriceEntry(
                model_name="m",
                input_per_mtok=Decimal("1"),
                output_per_mtok=Decimal("2"),
                as_of=date(2026, 1, 1),
            ),
        ),
    )
    assert book.get("m") is not None
    assert book.get("absent") is None
