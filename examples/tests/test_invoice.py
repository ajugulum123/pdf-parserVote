"""Tests for the invoice example (parser as abstaining voter)."""

from __future__ import annotations

import asyncio

from pdf_extract_core import DecisionPath, Vote, VoteSource
from pdf_extract_examples import invoice


def test_invoice_fields_all_accepted() -> None:
    audit = asyncio.run(invoice.run_invoice())
    by_name = {d.field_name: d for d in audit.field_decisions}

    assert set(by_name) == {"invoice_number", "total", "invoice_date", "vendor"}
    for decision in by_name.values():
        assert decision.path is DecisionPath.ACCEPTED


def test_parser_votes_on_known_fields_and_abstains_on_vendor() -> None:
    audit = asyncio.run(invoice.run_invoice())
    by_name = {d.field_name: d for d in audit.field_decisions}

    def parser_vote(field: str) -> Vote:
        return next(v for v in by_name[field].votes if v.source is VoteSource.PARSER)

    # The deterministic parser extracts the invoice number but abstains on the free-text vendor.
    assert parser_vote("invoice_number").raw_value == "INV-2048"
    assert parser_vote("vendor").abstained is True


def test_total_falls_back_to_labelled_total_due() -> None:
    audit = asyncio.run(invoice.run_invoice())
    by_name = {d.field_name: d for d in audit.field_decisions}

    # "Total due: $14,000.00" wins over the line-item/tax amounts on the page.
    assert by_name["total"].final_value == "14000"


def test_invoice_main_prints(capsys) -> None:  # type: ignore[no-untyped-def]
    invoice.main()
    out = capsys.readouterr().out
    assert "vendor" in out
    assert "parser=" in out
