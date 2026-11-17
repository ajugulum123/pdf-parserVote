"""Cost computation from a dated price book.

Prices are data, never logic: a :class:`PriceBook` is loaded from a dated configuration
file (``config/prices.yaml``, built in Phase 5) and passed in. :func:`compute_cost` is a
pure function over a call's token counts and that book. A model absent from the book
yields ``None`` — an unknown price is never guessed.
"""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from pdf_extract_core.models.audit import CallUsage

_PER_MILLION = Decimal(1_000_000)


class PriceEntry(BaseModel):
    """Per-million-token input and output prices for one model, as of a date.

    ``cached_input_per_mtok`` is the reduced per-million rate for cache-read (prompt-cache
    hit) input tokens; when unset, cache reads are priced at the full input rate.
    ``source_url`` records where the price was published, so a cost is traceable.
    """

    model_config = ConfigDict(frozen=True)

    model_name: str
    input_per_mtok: Decimal
    output_per_mtok: Decimal
    as_of: date
    cached_input_per_mtok: Decimal | None = None
    source_url: str | None = None


class PriceBook(BaseModel):
    """A dated set of model prices.

    ``batch_discount`` is the fraction (0-1) taken off a call's computed cost when it is
    submitted through a provider batch API; ``0`` means no discount.
    """

    model_config = ConfigDict(frozen=True)

    as_of: date
    entries: tuple[PriceEntry, ...] = ()
    batch_discount: Decimal = Decimal("0")

    def get(self, model_name: str) -> PriceEntry | None:
        for entry in self.entries:
            if entry.model_name == model_name:
                return entry
        return None


def compute_cost(
    usage: CallUsage, pricebook: PriceBook, *, batch: bool = False
) -> tuple[Decimal | None, str | None]:
    """Return ``(cost, price_as_of)`` for a call, or ``(None, None)`` if unpriced.

    The cost is ``input_tokens/1e6 * input_price + output_tokens/1e6 * output_price``,
    plus ``cached_tokens`` priced at the model's cache-read rate (falling back to the full
    input rate when no cache rate is set). When ``batch`` is true the book's
    ``batch_discount`` is applied to the whole call. A call with no model name, or a model
    absent from the book, is unpriced: ``(None, None)`` — an unknown price is never guessed.
    """
    if usage.model_name is None:
        return None, None
    entry = pricebook.get(usage.model_name)
    if entry is None:
        return None, None
    cached_rate = (
        entry.cached_input_per_mtok
        if entry.cached_input_per_mtok is not None
        else entry.input_per_mtok
    )
    cost = (
        Decimal(usage.input_tokens) / _PER_MILLION * entry.input_per_mtok
        + Decimal(usage.cached_tokens) / _PER_MILLION * cached_rate
        + Decimal(usage.output_tokens) / _PER_MILLION * entry.output_per_mtok
    )
    if batch and pricebook.batch_discount:
        cost *= Decimal(1) - pricebook.batch_discount
    return cost, entry.as_of.isoformat()
