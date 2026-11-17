"""Value normalization applied before votes are compared.

Two voters agree only after their raw strings are canonicalized the same way, so
``"$1,250.00"`` and ``"1250"`` compare equal and ``"15 Jan 2026"`` and ``"2026-01-15"``
compare equal. The rule to apply comes from each field's ``Normalization``.

:func:`normalize` is a total function: it always returns a string and never raises, so a
value that cannot be parsed under its rule falls back to trimmed, case-folded text rather
than crashing the gate (a parser abstains on invalid values; the LLM voters' values are
still normalized best-effort). Synonym maps are configurable via :class:`NormalizationConfig`.
"""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.schema import FieldSpec, Normalization

_WHITESPACE = re.compile(r"\s+")
_NON_NUMERIC = re.compile(r"[^\d.,\-]")

# Date input formats tried in order. ``dd/mm`` is tried before ``mm/dd`` (see plan).
_DATE_FORMATS: tuple[str, ...] = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%m/%d/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d %B %Y",
    "%d %b %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%B %d %Y",
    "%b %d %Y",
)


class NormalizationConfig(BaseModel):
    """Tunable inputs to normalization.

    ``synonyms`` maps a trimmed, case-folded surface form to its canonical form; it is
    applied to ``trim_casefold`` fields so configurable aliases collapse to one value.
    """

    model_config = ConfigDict(frozen=True)

    synonyms: dict[str, str] = Field(default_factory=dict)


def normalize(value: str, spec: FieldSpec, config: NormalizationConfig | None = None) -> str:
    """Return ``value`` canonicalized under ``spec``'s normalization rule."""
    cfg = config if config is not None else NormalizationConfig()
    match spec.normalization:
        case Normalization.NONE:
            return value.strip()
        case Normalization.TRIM_CASEFOLD:
            return _text(value, cfg)
        case Normalization.ISO_DATE:
            return _date(value, cfg)
        case Normalization.NUMBER | Normalization.CURRENCY:
            return _number(value, cfg)


def _text(value: str, config: NormalizationConfig) -> str:
    """Trim, collapse internal whitespace, case-fold, then apply the synonym map."""
    collapsed = _WHITESPACE.sub(" ", value.strip()).casefold()
    return config.synonyms.get(collapsed, collapsed)


def _number(value: str, config: NormalizationConfig) -> str:
    """Strip currency symbols and thousands separators to a canonical numeric string."""
    stripped = _NON_NUMERIC.sub("", value).replace(",", "")
    if not stripped or stripped in {"-", ".", "-."}:
        return _text(value, config)
    try:
        dec = Decimal(stripped)
    except InvalidOperation:
        return _text(value, config)
    # ``normalize()`` drops trailing zeros; ``f`` format avoids scientific notation, so
    # 1250.00 and 1250 both render as "1250" and compare equal. ``+ 0`` tidies "-0".
    return format((dec + 0).normalize(), "f")


def _date(value: str, config: NormalizationConfig) -> str:
    """Parse a date in a common format and return it as ``YYYY-MM-DD``."""
    candidate = value.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date().isoformat()
        except ValueError:
            continue
    return _text(value, config)
