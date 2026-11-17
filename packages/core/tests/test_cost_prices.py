"""Loading the dated price book from YAML."""

from decimal import Decimal
from pathlib import Path

import pytest

from pdf_extract_core.cost.prices import default_prices_path, load_price_book


def test_default_path_points_at_repo_config() -> None:
    path = default_prices_path()
    assert path.name == "prices.yaml"
    assert path.parent.name == "config"
    assert path.is_file()  # the committed price book exists


def test_loads_committed_price_book() -> None:
    book = load_price_book()
    assert book.batch_discount == Decimal("0.5")
    sonnet = book.get("claude-sonnet-5-5")
    assert sonnet is not None
    assert sonnet.input_per_mtok == Decimal("2.00")
    assert sonnet.output_per_mtok == Decimal("10.00")
    assert sonnet.cached_input_per_mtok == Decimal("0.10")
    assert sonnet.source_url is not None and sonnet.source_url.startswith("https://")
    assert book.get("claude-opus-5-5") is not None
    assert book.get("gemini-2.5-flash") is not None


def test_loads_from_an_explicit_path(tmp_path: Path) -> None:
    doc = tmp_path / "prices.yaml"
    doc.write_text(
        "as_of: 2026-11-16\n"
        "batch_discount: 0.25\n"
        "models:\n"
        "  - model_name: x\n"
        "    input_per_mtok: 1.5\n"
        "    output_per_mtok: 7.5\n"
        "    as_of: 2026-11-16\n",
        encoding="utf-8",
    )
    book = load_price_book(doc)
    assert book.batch_discount == Decimal("0.25")
    entry = book.get("x")
    assert entry is not None
    assert entry.input_per_mtok == Decimal("1.5")
    assert entry.cached_input_per_mtok is None


def test_missing_models_is_rejected(tmp_path: Path) -> None:
    doc = tmp_path / "prices.yaml"
    doc.write_text("as_of: 2026-11-16\nmodels: []\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no models"):
        load_price_book(doc)


def test_non_mapping_document_is_rejected(tmp_path: Path) -> None:
    doc = tmp_path / "prices.yaml"
    doc.write_text("- just\n- a\n- list\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not a mapping"):
        load_price_book(doc)
