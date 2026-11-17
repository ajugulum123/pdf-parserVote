"""Load a :class:`~pdf_extract_core.pricing.PriceBook` from ``config/prices.yaml``.

The file is the single source of model prices (see the repo-root ``config/prices.yaml``).
This loader is the only code that reads it; everything else takes a ``PriceBook`` object.
No price is ever defaulted or guessed here — a malformed file raises rather than inventing
a number.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from pdf_extract_core.pricing import PriceBook, PriceEntry


def default_prices_path() -> Path:
    """Return the repo-root ``config/prices.yaml`` path, resolved from this module.

    The package lives at ``packages/core/src/pdf_extract_core/cost/prices.py``; the repo
    root is five parents up, and the config file sits in ``config/`` beneath it.
    """
    return Path(__file__).resolve().parents[5] / "config" / "prices.yaml"


def load_price_book(path: str | Path | None = None) -> PriceBook:
    """Parse a dated price book from YAML.

    ``path`` defaults to the repo-root ``config/prices.yaml``. The document must have a
    top-level ``as_of`` date and a ``models`` list; ``batch_discount`` is optional.
    """
    resolved = Path(path) if path is not None else default_prices_path()
    raw: Any = yaml.safe_load(resolved.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"price book {resolved} is not a mapping")
    models = raw.get("models")
    if not isinstance(models, list) or not models:
        raise ValueError(f"price book {resolved} has no models")
    entries = tuple(_entry(model, resolved) for model in models)
    return PriceBook(
        as_of=_as_date(raw["as_of"]),
        entries=entries,
        batch_discount=Decimal(str(raw.get("batch_discount", "0"))),
    )


def _entry(model: Any, source: Path) -> PriceEntry:
    if not isinstance(model, dict):
        raise ValueError(f"price book {source} has a non-mapping model entry")
    cached = model.get("cached_input_per_mtok")
    return PriceEntry(
        model_name=str(model["model_name"]),
        input_per_mtok=Decimal(str(model["input_per_mtok"])),
        output_per_mtok=Decimal(str(model["output_per_mtok"])),
        as_of=_as_date(model["as_of"]),
        cached_input_per_mtok=None if cached is None else Decimal(str(cached)),
        source_url=None if model.get("source_url") is None else str(model["source_url"]),
    )


def _as_date(value: Any) -> date:
    """Accept a ``datetime.date`` (PyYAML parses ``YYYY-MM-DD``) or an ISO string."""
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))
