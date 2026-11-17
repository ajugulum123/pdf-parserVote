"""Phase 5 pricing extensions: cache-read cost, batch discount, traceable source."""

from datetime import UTC, date, datetime
from decimal import Decimal

from pdf_extract_core.models.audit import CallKind, CallUsage
from pdf_extract_core.pricing import PriceBook, PriceEntry, compute_cost


def _book() -> PriceBook:
    return PriceBook(
        as_of=date(2026, 11, 16),
        batch_discount=Decimal("0.5"),
        entries=(
            PriceEntry(
                model_name="m",
                input_per_mtok=Decimal("2"),
                output_per_mtok=Decimal("10"),
                cached_input_per_mtok=Decimal("0.1"),
                as_of=date(2026, 11, 16),
                source_url="https://example.test/prices",
            ),
        ),
    )


def _usage(*, inp: int, out: int, cached: int = 0) -> CallUsage:
    return CallUsage(
        call_id="c",
        kind=CallKind.LLM_EXTRACT,
        source="llm_a",
        model_name="m",
        input_tokens=inp,
        output_tokens=out,
        cached_tokens=cached,
        timestamp=datetime(2026, 11, 16, tzinfo=UTC),
    )


def test_cached_tokens_are_priced_at_the_cache_rate() -> None:
    # 1M input @ $2 + 1M cached @ $0.1 + 1M output @ $10 = $12.1.
    cost, as_of = compute_cost(_usage(inp=1_000_000, out=1_000_000, cached=1_000_000), _book())
    assert cost == Decimal("12.1")
    assert as_of == "2026-11-16"


def test_cached_tokens_fall_back_to_input_rate_when_unpriced() -> None:
    book = PriceBook(
        as_of=date(2026, 11, 16),
        entries=(
            PriceEntry(
                model_name="m",
                input_per_mtok=Decimal("2"),
                output_per_mtok=Decimal("10"),
                as_of=date(2026, 11, 16),
            ),
        ),
    )
    cost, _ = compute_cost(_usage(inp=0, out=0, cached=1_000_000), book)
    assert cost == Decimal("2")


def test_batch_discount_halves_the_cost() -> None:
    full, _ = compute_cost(_usage(inp=1_000_000, out=0), _book())
    discounted, _ = compute_cost(_usage(inp=1_000_000, out=0), _book(), batch=True)
    assert full == Decimal("2")
    assert discounted == Decimal("1.0")


def test_batch_flag_without_a_discount_is_a_no_op() -> None:
    book = _book().model_copy(update={"batch_discount": Decimal("0")})
    full, _ = compute_cost(_usage(inp=1_000_000, out=0), book)
    batched, _ = compute_cost(_usage(inp=1_000_000, out=0), book, batch=True)
    assert full == batched == Decimal("2")


def test_source_url_round_trips() -> None:
    entry = _book().get("m")
    assert entry is not None
    assert entry.source_url == "https://example.test/prices"
