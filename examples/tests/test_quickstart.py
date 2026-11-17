"""Tests for the README quickstart example."""

from __future__ import annotations

import asyncio

from pdf_extract_core import DecisionPath, GroundingStatus
from pdf_extract_examples import quickstart


def test_quickstart_accepts_every_field_with_grounding() -> None:
    audit = asyncio.run(quickstart.run_quickstart())

    assert audit.client_id == "demo"
    assert {d.field_name for d in audit.field_decisions} == {
        "invoice_number",
        "total",
        "invoice_date",
    }
    for decision in audit.field_decisions:
        assert decision.path is DecisionPath.ACCEPTED
        assert decision.grounding.status is GroundingStatus.FOUND
        assert decision.final_value is not None


def test_quickstart_normalizes_values() -> None:
    audit = asyncio.run(quickstart.run_quickstart())
    by_name = {d.field_name: d for d in audit.field_decisions}

    # Currency is stripped to a canonical numeric string; the id is case-folded.
    assert by_name["total"].final_value == "4250"
    assert by_name["invoice_number"].final_value == "inv-1001"
    assert by_name["invoice_date"].final_value == "2026-03-14"


def test_quickstart_skips_second_voter_on_clean_page() -> None:
    audit = asyncio.run(quickstart.run_quickstart())
    gates = {(g.gate, g.outcome) for g in audit.gate_decisions}

    assert ("triage", "clean") in gates
    assert ("second_voter", "skipped") in gates


def test_quickstart_records_versions_and_cost() -> None:
    audit = asyncio.run(quickstart.run_quickstart())

    # Every LLM/OCR call carries a usage row; at least the first voter ran.
    assert audit.usages
    assert audit.versions.python
    assert any(u.source == "llm_a" for u in audit.usages)


def test_quickstart_main_prints(capsys) -> None:  # type: ignore[no-untyped-def]
    quickstart.main()
    out = capsys.readouterr().out
    assert "invoice_number" in out
    assert "accepted" in out
