"""Glue between the votes and the pure decision table.

:func:`gate_field` grounds each distinct candidate value against the page, then calls the
pure :func:`~pdf_extract_core.voting.table.decide_field`. It returns the decision together
with the grounding evidence for the chosen value and for every candidate, so the pipeline
can attach it to the stored :class:`~pdf_extract_core.models.decision.FieldDecision`.
"""

from dataclasses import dataclass, field

from pdf_extract_core.grounding import ground
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus
from pdf_extract_core.models.document import Page
from pdf_extract_core.models.schema import FieldSpec
from pdf_extract_core.models.vote import Vote
from pdf_extract_core.voting.policy import VotingPolicy
from pdf_extract_core.voting.table import VotingDecision, decide_field


@dataclass(frozen=True)
class FieldVotes:
    """The three votes for one field; ``llm_b`` is ``None`` when the voter was skipped."""

    parser: Vote
    llm_a: Vote
    llm_b: Vote | None


@dataclass(frozen=True)
class GatedField:
    """A gate decision plus the grounding evidence behind it."""

    decision: VotingDecision
    grounding: GroundingResult
    grounding_by_value: dict[str, GroundingResult] = field(default_factory=dict)


def gate_field(spec: FieldSpec, votes: FieldVotes, page: Page, policy: VotingPolicy) -> GatedField:
    """Ground the candidates and decide the field."""
    candidates = _candidate_votes(votes)
    grounding_by_value = {
        vote.normalized_value: ground(
            vote.raw_value or "",
            vote.normalized_value or "",
            page,
            spec,
            policy.grounding,
            policy.normalization,
        )
        for vote in candidates
        if vote.normalized_value is not None
    }
    grounded = {value: result.found for value, result in grounding_by_value.items()}

    decision = decide_field(
        parser=votes.parser,
        llm_a=votes.llm_a,
        llm_b=votes.llm_b,
        spec=spec,
        grounded=grounded,
    )

    chosen = decision.value
    grounding = (
        grounding_by_value.get(chosen, GroundingResult(status=GroundingStatus.NOT_FOUND))
        if chosen is not None
        else GroundingResult(status=GroundingStatus.NOT_FOUND)
    )
    return GatedField(decision=decision, grounding=grounding, grounding_by_value=grounding_by_value)


def _candidate_votes(votes: FieldVotes) -> list[Vote]:
    """Non-abstaining votes, deduped by normalized value, in parser → A → B order."""
    seen: set[str] = set()
    out: list[Vote] = []
    for vote in (votes.parser, votes.llm_a, votes.llm_b):
        if vote is None or vote.normalized_value is None:
            continue
        if vote.normalized_value in seen:
            continue
        seen.add(vote.normalized_value)
        out.append(vote)
    return out
