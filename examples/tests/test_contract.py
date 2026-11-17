"""Tests for the contract example (judge escalation, no parser)."""

from __future__ import annotations

import asyncio

from pdf_extract_core import DecisionPath
from pdf_extract_examples import contract


def test_agreed_fields_accepted_disputed_field_judged() -> None:
    audit = asyncio.run(contract.run_contract())
    by_name = {d.field_name: d for d in audit.field_decisions}

    for field in ("party_a", "party_b", "effective_date", "term_months"):
        assert by_name[field].path is DecisionPath.ACCEPTED

    # The two voters disagree on governing_law, so it goes to the judge.
    assert by_name["governing_law"].path is DecisionPath.JUDGE


def test_judge_picks_the_grounded_candidate() -> None:
    audit = asyncio.run(contract.run_contract())
    by_name = {d.field_name: d for d in audit.field_decisions}

    governing = by_name["governing_law"]
    assert governing.final_value == "Delaware"
    assert governing.judge is not None
    assert governing.judge.chosen_value == "Delaware"


def test_voting_gate_records_the_escalation() -> None:
    audit = asyncio.run(contract.run_contract())
    escalations = [
        g for g in audit.gate_decisions if g.gate == "voting" and g.outcome == "escalated"
    ]
    judge_gates = [g for g in audit.gate_decisions if g.gate == "judge"]

    assert len(escalations) == 1
    assert escalations[0].field_name == "governing_law"
    assert any(g.outcome == "accepted" for g in judge_gates)


def test_no_parser_means_parser_abstains_everywhere() -> None:
    audit = asyncio.run(contract.run_contract())
    from pdf_extract_core import VoteSource

    for decision in audit.field_decisions:
        parser = next(v for v in decision.votes if v.source is VoteSource.PARSER)
        assert parser.abstained is True


def test_contract_main_prints(capsys) -> None:  # type: ignore[no-untyped-def]
    contract.main()
    out = capsys.readouterr().out
    assert "governing_law" in out
    assert "judge" in out
