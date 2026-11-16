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
    """Per-million-token input and output prices for one model, as of a date."""

    model_config = ConfigDict(frozen=True)

    model_name: str
    input_per_mtok: Decimal
    output_per_mtok: Decimal
    as_of: date


class PriceBook(BaseModel):
    """A dated set of model prices."""

    model_config = ConfigDict(frozen=True)

    as_of: date
    entries: tuple[PriceEntry, ...] = ()

    def get(self, model_name: str) -> PriceEntry | None:
        for entry in self.entries:
            if entry.model_name == model_name:
                return entry
        return None


def compute_cost(usage: CallUsage, pricebook: PriceBook) -> tuple[Decimal | None, str | None]:
    """Return ``(cost, price_as_of)`` for a call, or ``(None, None)`` if unpriced.

    The cost is ``input_tokens/1e6 * input_price + output_tokens/1e6 * output_price``.
    When the call has no model name, or the model is not in the price book, the cost is
    ``None`` and no date is reported.
    """
    if usage.model_name is None:
        return None, None
    entry = pricebook.get(usage.model_name)
    if entry is None:
        return None, None
    cost = (
        Decimal(usage.input_tokens) / _PER_MILLION * entry.input_per_mtok
        + Decimal(usage.output_tokens) / _PER_MILLION * entry.output_per_mtok
    )
    return cost, entry.as_of.isoformat()
