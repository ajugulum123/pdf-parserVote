"""Adjudicate an escalated field: run the judge, then decide accept vs. human review.

:func:`adjudicate` is the Phase-4 replacement for the judge/human stub. It builds the
anonymized, shuffled candidates, calls the configured judge provider with the cropped page
region and per-candidate grounding, validates the reply strictly (no new values, cited
snippet), re-grounds the pick, and returns a :class:`JudgeOutcome` describing whether to
accept the value or send the field to a human — and, when the latter, why. The only I/O is
the single ``LlmProvider.judge`` call; grounding is injected as a callback so this stays
decoupled from page/spec plumbing and easily testable with the fake provider.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from time import perf_counter

from pdf_extract_core.adapters.llm import LlmProvider, TokenUsage
from pdf_extract_core.judge.candidates import build_candidates
from pdf_extract_core.judge.policy import JudgePolicy
from pdf_extract_core.judge.validate import validate_judge_result
from pdf_extract_core.models.decision import (
    GroundingResult,
    GroundingStatus,
    JudgeResult,
)
from pdf_extract_core.models.schema import FieldSpec
from pdf_extract_core.models.vote import Vote, VoteSource

_NOT_FOUND = GroundingResult(status=GroundingStatus.NOT_FOUND)


class ReviewReason(StrEnum):
    """Why an escalated field fell through the judge to a human."""

    JUDGE_NONE = "judge_none"
    """The judge answered ``none`` (or its output was malformed)."""

    JUDGE_UNGROUNDED = "judge_ungrounded"
    """The judge picked a value that failed the grounding check."""

    JUDGE_RESOLVED_CRITICAL = "judge_resolved_critical"
    """A critical field was resolved by the judge alone; policy requires a human to confirm."""


@dataclass(frozen=True)
class JudgeOutcome:
    """The result of adjudicating one escalated field.

    ``accepted_value``/``grounding`` are set only when the judge pick is accepted outright.
    When ``needs_review`` is set the field goes to a human and ``review_reason`` says why;
    the (advisory) judge ``result`` is still carried for the audit trail. ``winning_sources``
    names the original voters whose value the judge chose, for the source-win audit hook.
    """

    result: JudgeResult
    accepted_value: str | None
    grounding: GroundingResult
    winning_sources: tuple[VoteSource, ...]
    needs_review: bool
    review_reason: ReviewReason | None
    usage: TokenUsage
    latency_ms: float


async def adjudicate(
    *,
    spec: FieldSpec,
    votes: Sequence[Vote],
    grounding_by_value: dict[str, GroundingResult],
    crop: bytes,
    judge: LlmProvider,
    policy: JudgePolicy,
    ground_pick: Callable[[str], GroundingResult],
) -> JudgeOutcome:
    """Run the judge over the field's candidates and decide accept vs. review."""
    context = build_candidates(votes, grounding_by_value, seed=policy.shuffle_seed)

    start = perf_counter()
    output = await judge.judge(context.candidates, crop, context.grounding)
    latency_ms = (perf_counter() - start) * 1000.0

    result = validate_judge_result(
        output.result, context.candidates, require_citation=policy.require_citation
    )

    if result.chosen_value is None:
        return _review(result, ReviewReason.JUDGE_NONE, output.usage, latency_ms)

    grounded = ground_pick(result.chosen_value)
    if not grounded.found:
        return _review(result, ReviewReason.JUDGE_UNGROUNDED, output.usage, latency_ms)

    winning_sources = context.sources_by_value.get(result.chosen_value, ())
    if spec.critical and policy.review_judge_resolved_critical:
        return _review(
            result, ReviewReason.JUDGE_RESOLVED_CRITICAL, output.usage, latency_ms, winning_sources
        )

    return JudgeOutcome(
        result=result,
        accepted_value=result.chosen_value,
        grounding=grounded,
        winning_sources=winning_sources,
        needs_review=False,
        review_reason=None,
        usage=output.usage,
        latency_ms=latency_ms,
    )


def _review(
    result: JudgeResult,
    reason: ReviewReason,
    usage: TokenUsage,
    latency_ms: float,
    winning_sources: tuple[VoteSource, ...] = (),
) -> JudgeOutcome:
    return JudgeOutcome(
        result=result,
        accepted_value=None,
        grounding=_NOT_FOUND,
        winning_sources=winning_sources,
        needs_review=True,
        review_reason=reason,
        usage=usage,
        latency_ms=latency_ms,
    )
