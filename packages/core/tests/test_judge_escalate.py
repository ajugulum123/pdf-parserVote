"""Adjudication: the judge decides, then accept vs. human review with a reason."""

import asyncio
from collections.abc import Callable, Container

from pdf_extract_core.judge.escalate import JudgeOutcome, ReviewReason, adjudicate
from pdf_extract_core.judge.policy import JudgePolicy
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus, JudgeResult
from pdf_extract_core.models.schema import FieldSpec, FieldType, Normalization
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.testing.fakes import FakeLlmProvider


def _spec(*, critical: bool) -> FieldSpec:
    return FieldSpec(
        name="f",
        type=FieldType.STRING,
        normalization=Normalization.TRIM_CASEFOLD,
        critical=critical,
    )


def _ground(found_values: Container[str]) -> Callable[[str], GroundingResult]:
    def ground_pick(value: str) -> GroundingResult:
        status = GroundingStatus.FOUND if value in found_values else GroundingStatus.NOT_FOUND
        return GroundingResult(status=status, snippet=value if value in found_values else None)

    return ground_pick


def _run(
    *,
    votes: list[Vote],
    judge: FakeLlmProvider,
    found: Container[str],
    spec: FieldSpec,
    policy: JudgePolicy,
    grounding_by_value: dict[str, GroundingResult] | None = None,
) -> JudgeOutcome:
    return asyncio.run(
        adjudicate(
            spec=spec,
            votes=votes,
            grounding_by_value=grounding_by_value or {},
            crop=b"crop",
            judge=judge,
            policy=policy,
            ground_pick=_ground(found),
        )
    )


def _disagreeing_votes() -> list[Vote]:
    return [
        Vote.abstain(VoteSource.PARSER, "no parser"),
        Vote.value(VoteSource.LLM_A, "X", "x"),
        Vote.value(VoteSource.LLM_B, "Y", "y"),
    ]


def test_judge_none_goes_to_review() -> None:
    judge = FakeLlmProvider(role="judge", judge_accepts=[])
    out = _run(
        votes=_disagreeing_votes(),
        judge=judge,
        found={"X", "Y"},
        spec=_spec(critical=True),
        policy=JudgePolicy(shuffle_seed=0),
    )
    assert out.needs_review is True
    assert out.review_reason is ReviewReason.JUDGE_NONE
    assert out.accepted_value is None


def test_ungrounded_pick_goes_to_review() -> None:
    judge = FakeLlmProvider(role="judge", judge_accepts=["X"])
    out = _run(
        votes=_disagreeing_votes(),
        judge=judge,
        found=set(),  # nothing grounds
        spec=_spec(critical=True),
        policy=JudgePolicy(shuffle_seed=0),
    )
    assert out.needs_review is True
    assert out.review_reason is ReviewReason.JUDGE_UNGROUNDED
    assert out.result.chosen_value == "X"  # advisory pick carried for the audit trail


def test_grounded_pick_accepted() -> None:
    judge = FakeLlmProvider(role="judge", judge_accepts=["X"])
    out = _run(
        votes=_disagreeing_votes(),
        judge=judge,
        found={"X"},
        spec=_spec(critical=False),
        policy=JudgePolicy(shuffle_seed=0),
    )
    assert out.needs_review is False
    assert out.accepted_value == "X"
    assert out.grounding.found is True
    assert out.winning_sources == (VoteSource.LLM_A,)


def test_new_value_is_treated_as_none() -> None:
    judge = FakeLlmProvider(
        role="judge", judge_result=JudgeResult(chosen_value="NOT-A-CANDIDATE", snippet="s")
    )
    out = _run(
        votes=_disagreeing_votes(),
        judge=judge,
        found={"NOT-A-CANDIDATE", "X", "Y"},
        spec=_spec(critical=True),
        policy=JudgePolicy(shuffle_seed=0),
    )
    assert out.needs_review is True
    assert out.review_reason is ReviewReason.JUDGE_NONE
    assert out.result.chosen_value is None
    assert "not among the candidates" in out.result.reason


def test_critical_judge_alone_reviewed_when_policy_on() -> None:
    judge = FakeLlmProvider(role="judge", judge_accepts=["X"])
    out = _run(
        votes=_disagreeing_votes(),
        judge=judge,
        found={"X"},
        spec=_spec(critical=True),
        policy=JudgePolicy(shuffle_seed=0, review_judge_resolved_critical=True),
    )
    assert out.needs_review is True
    assert out.review_reason is ReviewReason.JUDGE_RESOLVED_CRITICAL
    assert out.winning_sources == (VoteSource.LLM_A,)


def test_critical_judge_alone_accepted_when_policy_off() -> None:
    judge = FakeLlmProvider(role="judge", judge_accepts=["X"])
    out = _run(
        votes=_disagreeing_votes(),
        judge=judge,
        found={"X"},
        spec=_spec(critical=True),
        policy=JudgePolicy(shuffle_seed=0, review_judge_resolved_critical=False),
    )
    assert out.needs_review is False
    assert out.accepted_value == "X"


def test_winning_sources_credit_all_agreeing_voters() -> None:
    votes = [
        Vote.value(VoteSource.PARSER, "X", "x"),
        Vote.value(VoteSource.LLM_A, "X", "x"),  # agrees with the parser
        Vote.value(VoteSource.LLM_B, "Y", "y"),
    ]
    judge = FakeLlmProvider(role="judge", judge_accepts=["X"])
    out = _run(
        votes=votes,
        judge=judge,
        found={"X"},
        spec=_spec(critical=False),
        policy=JudgePolicy(shuffle_seed=1),
    )
    assert out.winning_sources == (VoteSource.PARSER, VoteSource.LLM_A)


def test_usage_and_latency_recorded() -> None:
    judge = FakeLlmProvider(role="judge", judge_accepts=["X"])
    out = _run(
        votes=_disagreeing_votes(),
        judge=judge,
        found={"X"},
        spec=_spec(critical=False),
        policy=JudgePolicy(shuffle_seed=0),
    )
    assert out.usage.input_tokens > 0
    assert out.latency_ms >= 0.0
