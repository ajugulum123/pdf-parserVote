"""Audit hooks: source-win counting and seedable sampling of judge decisions."""

from datetime import UTC, datetime

from pdf_extract_core.judge.metrics import (
    judge_source_wins,
    sample_judge_decisions,
    winning_sources,
)
from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import (
    DecisionPath,
    FieldDecision,
    GroundingResult,
    GroundingStatus,
    JudgeResult,
)
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.testing import samples

_NOW = datetime(2026, 1, 16, tzinfo=UTC)


def _judge_decision(name: str, chosen: str, votes: tuple[Vote, ...]) -> FieldDecision:
    return FieldDecision(
        field_name=name,
        final_value=chosen,
        path=DecisionPath.JUDGE,
        grounding=GroundingResult(status=GroundingStatus.FOUND, snippet=chosen),
        votes=votes,
        judge=JudgeResult(chosen_value=chosen, snippet=chosen),
    )


def _audit(doc_id: str, decisions: tuple[FieldDecision, ...]) -> AuditRecord:
    return AuditRecord(
        document_id=doc_id,
        client_id="c",
        versions=samples.make_version_info(),
        field_decisions=decisions,
        started_at=_NOW,
        finished_at=_NOW,
    )


def test_winning_sources_credits_agreeing_voters() -> None:
    votes = (
        Vote.value(VoteSource.PARSER, "X", "x"),
        Vote.value(VoteSource.LLM_A, "X", "x"),
        Vote.value(VoteSource.LLM_B, "Y", "y"),
    )
    decision = _judge_decision("f", "X", votes)
    assert winning_sources(decision) == (VoteSource.PARSER, VoteSource.LLM_A)


def test_winning_sources_empty_without_judge() -> None:
    decision = FieldDecision(
        field_name="f",
        final_value="X",
        path=DecisionPath.ACCEPTED,
        grounding=GroundingResult(status=GroundingStatus.FOUND),
        votes=(Vote.value(VoteSource.LLM_A, "X", "x"),),
    )
    assert winning_sources(decision) == ()


def test_judge_source_wins_counts_only_judge_path() -> None:
    parser_wins = _judge_decision(
        "a",
        "X",
        (
            Vote.value(VoteSource.PARSER, "X", "x"),
            Vote.value(VoteSource.LLM_A, "Y", "y"),
            Vote.value(VoteSource.LLM_B, "Z", "z"),
        ),
    )
    llm_b_wins = _judge_decision(
        "b",
        "Q",
        (
            Vote.abstain(VoteSource.PARSER, "none"),
            Vote.value(VoteSource.LLM_A, "W", "w"),
            Vote.value(VoteSource.LLM_B, "Q", "q"),
        ),
    )
    accepted = FieldDecision(
        field_name="c",
        final_value="x",
        path=DecisionPath.ACCEPTED,
        grounding=GroundingResult(status=GroundingStatus.FOUND),
        votes=(Vote.value(VoteSource.LLM_A, "X", "x"),),
    )
    audits = [_audit("d1", (parser_wins, accepted)), _audit("d2", (llm_b_wins,))]
    counts = judge_source_wins(audits)
    assert counts == {VoteSource.PARSER: 1, VoteSource.LLM_A: 0, VoteSource.LLM_B: 1}


def test_source_wins_shape_is_always_complete() -> None:
    assert judge_source_wins([]) == dict.fromkeys(VoteSource, 0)


def _population_audit() -> AuditRecord:
    decisions = tuple(
        _judge_decision(f"f{i}", "X", (Vote.value(VoteSource.LLM_A, "X", "x"),)) for i in range(5)
    )
    return _audit("doc", decisions)


def test_sample_is_seeded_and_bounded() -> None:
    audit = _population_audit()
    first = sample_judge_decisions([audit], count=2, seed=11)
    second = sample_judge_decisions([audit], count=2, seed=11)
    assert len(first) == 2
    assert [s.decision.field_name for s in first] == [s.decision.field_name for s in second]


def test_sample_caps_at_population() -> None:
    audit = _population_audit()
    assert len(sample_judge_decisions([audit], count=99, seed=0)) == 5


def test_sample_nonpositive_is_empty() -> None:
    audit = _population_audit()
    assert sample_judge_decisions([audit], count=0, seed=0) == []


def test_sample_only_includes_judge_decisions() -> None:
    accepted = FieldDecision(
        field_name="acc",
        final_value="x",
        path=DecisionPath.ACCEPTED,
        grounding=GroundingResult(status=GroundingStatus.FOUND),
        votes=(Vote.value(VoteSource.LLM_A, "X", "x"),),
    )
    judged = _judge_decision("jud", "X", (Vote.value(VoteSource.LLM_A, "X", "x"),))
    audit = _audit("doc", (accepted, judged))
    samples_out = sample_judge_decisions([audit], count=5, seed=0)
    assert [s.decision.field_name for s in samples_out] == ["jud"]
