"""Tests for value normalization: dates, numbers/currency, text and synonyms."""

import pytest

from pdf_extract_core.models.schema import FieldSpec, FieldType, Normalization
from pdf_extract_core.normalize import NormalizationConfig, normalize


def _spec(rule: Normalization, ftype: FieldType = FieldType.STRING) -> FieldSpec:
    return FieldSpec(name="f", type=ftype, normalization=rule)


def test_none_rule_only_trims() -> None:
    spec = _spec(Normalization.NONE)
    assert normalize("  INV-42  ", spec) == "INV-42"


def test_trim_casefold_collapses_and_lowercases() -> None:
    spec = _spec(Normalization.TRIM_CASEFOLD)
    assert normalize("  Acme   Corp \t", spec) == "acme corp"


def test_synonym_map_applied_to_text() -> None:
    spec = _spec(Normalization.TRIM_CASEFOLD)
    cfg = NormalizationConfig(synonyms={"acme corp": "acme corporation"})
    assert normalize("ACME Corp", spec, cfg) == "acme corporation"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("$1,250.00", "1250"),
        ("1250", "1250"),
        ("1,250.50", "1250.5"),
        ("€2.00", "2"),  # '.' is the decimal point; trailing zeros dropped
        ("-0.00", "0"),
        ("USD 99.90", "99.9"),
    ],
)
def test_number_and_currency_canonicalize(raw: str, expected: str) -> None:
    spec = _spec(Normalization.CURRENCY, FieldType.CURRENCY)
    assert normalize(raw, spec) == expected


def test_currency_equal_to_plain_number() -> None:
    cur = normalize("$1,250.00", _spec(Normalization.CURRENCY, FieldType.CURRENCY))
    num = normalize("1250", _spec(Normalization.NUMBER, FieldType.NUMBER))
    assert cur == num == "1250"


def test_number_unparseable_falls_back_to_text() -> None:
    spec = _spec(Normalization.NUMBER, FieldType.NUMBER)
    assert normalize("N/A", spec) == "n/a"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-01-15", "2026-01-15"),
        ("15/01/2026", "2026-01-15"),  # dd/mm tried before mm/dd
        ("15 January 2026", "2026-01-15"),
        ("Jan 15, 2026", "2026-01-15"),
        ("2026/01/15", "2026-01-15"),
    ],
)
def test_iso_date_parses_common_formats(raw: str, expected: str) -> None:
    spec = _spec(Normalization.ISO_DATE, FieldType.DATE)
    assert normalize(raw, spec) == expected


def test_unparseable_date_falls_back_to_text() -> None:
    spec = _spec(Normalization.ISO_DATE, FieldType.DATE)
    assert normalize("sometime in Q1", spec) == "sometime in q1"
