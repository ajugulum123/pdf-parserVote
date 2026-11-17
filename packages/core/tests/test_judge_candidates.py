"""Anonymized, shuffled candidate assembly for the judge."""

from pdf_extract_core.judge.candidates import build_candidates
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus
from pdf_extract_core.models.vote import Vote, VoteSource


def _found() -> GroundingResult:
    return GroundingResult(status=GroundingStatus.FOUND, snippet="x")


def _not_found() -> GroundingResult:
    return GroundingResult(status=GroundingStatus.NOT_FOUND)


def _votes() -> list[Vote]:
    return [
        Vote.value(VoteSource.PARSER, "A", "a"),
        Vote.value(VoteSource.LLM_A, "A", "a"),  # same normalized value as the parser
        Vote.value(VoteSource.LLM_B, "B", "b"),
    ]


def test_dedup_by_normalized_value() -> None:
    ctx = build_candidates(_votes(), {"a": _found(), "b": _not_found()}, seed=0)
    assert {c.value for c in ctx.candidates} == {"A", "B"}
    assert len(ctx.candidates) == 2


def test_sources_credit_every_agreeing_voter() -> None:
    ctx = build_candidates(_votes(), {}, seed=0)
    assert ctx.sources_by_value["A"] == (VoteSource.PARSER, VoteSource.LLM_A)
    assert ctx.sources_by_value["B"] == (VoteSource.LLM_B,)


def test_ids_are_opaque_and_positional() -> None:
    ctx = build_candidates(_votes(), {}, seed=3)
    assert [c.candidate_id for c in ctx.candidates] == ["cand-0", "cand-1"]


def test_grounding_stays_aligned_to_candidates() -> None:
    ctx = build_candidates(_votes(), {"a": _found(), "b": _not_found()}, seed=7)
    by_value = {c.value: g for c, g in zip(ctx.candidates, ctx.grounding, strict=True)}
    assert by_value["A"].found is True
    assert by_value["B"].found is False


def test_abstentions_are_dropped() -> None:
    votes = [
        Vote.abstain(VoteSource.PARSER, "no parser"),
        Vote.value(VoteSource.LLM_A, "A", "a"),
    ]
    ctx = build_candidates(votes, {}, seed=0)
    assert [c.value for c in ctx.candidates] == ["A"]
    assert VoteSource.PARSER not in {s for srcs in ctx.sources_by_value.values() for s in srcs}


def test_seeded_shuffle_is_deterministic() -> None:
    votes = [Vote.value(VoteSource.LLM_A, v, v.lower()) for v in ("A", "B", "C", "D", "E")]
    first = build_candidates(votes, {}, seed=42)
    second = build_candidates(votes, {}, seed=42)
    assert [c.value for c in first.candidates] == [c.value for c in second.candidates]


def test_shuffle_actually_permutes() -> None:
    values = [chr(ord("A") + i) for i in range(8)]
    votes = [Vote.value(VoteSource.LLM_A, v, v.lower()) for v in values]
    orders = {
        tuple(c.value for c in build_candidates(votes, {}, seed=s).candidates) for s in range(20)
    }
    # Across seeds the anonymized order varies and is not pinned to the input order.
    assert len(orders) > 1
    assert tuple(values) not in orders or len(orders) > 1
