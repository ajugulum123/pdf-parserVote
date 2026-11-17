"""Audit hooks over judge decisions.

Two read-side helpers over stored :class:`~pdf_extract_core.models.audit.AuditRecord`s, so
quality can be watched without changing the pipeline: :func:`judge_source_wins` records how
often each original voter's value is the one the judge chose (a persistently losing voter,
or a parser the judge keeps overriding, is a signal worth acting on), and
:func:`sample_judge_decisions` draws a reproducible random sample of judge-resolved fields
for hand-checking — gate false-negatives show up nowhere else.

Winning sources are recomputed from the stored votes: the voters whose normalized value
equals the chosen candidate's all count as winners, so agreement is credited, not just the
one surface form shown to the judge.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from random import Random

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import DecisionPath, FieldDecision
from pdf_extract_core.models.vote import Vote, VoteSource


@dataclass(frozen=True)
class JudgeSample:
    """One judge-resolved field drawn for hand-checking, with its source document id."""

    document_id: str
    decision: FieldDecision


def winning_sources(decision: FieldDecision) -> tuple[VoteSource, ...]:
    """The voter sources whose value the judge chose for ``decision`` (empty if not applicable)."""
    if decision.judge is None or decision.judge.chosen_value is None:
        return ()
    chosen = decision.judge.chosen_value
    chosen_norm = _normalized_for_raw(decision.votes, chosen)
    return tuple(vote.source for vote in decision.votes if _matches(vote, chosen, chosen_norm))


def judge_source_wins(audits: Iterable[AuditRecord]) -> dict[VoteSource, int]:
    """Count, across ``audits``, how often each source produced the value the judge chose.

    Only fields on the judge decision path are counted. Every source starts at zero so the
    result always has a predictable shape.
    """
    counts: dict[VoteSource, int] = dict.fromkeys(VoteSource, 0)
    for audit in audits:
        for decision in audit.field_decisions:
            if decision.path is not DecisionPath.JUDGE:
                continue
            for source in winning_sources(decision):
                counts[source] += 1
    return counts


def sample_judge_decisions(
    audits: Iterable[AuditRecord], *, count: int, seed: int | None = None
) -> list[JudgeSample]:
    """Draw up to ``count`` judge-resolved fields at random (seedable) for hand-checking."""
    population = [
        JudgeSample(document_id=audit.document_id, decision=decision)
        for audit in audits
        for decision in audit.field_decisions
        if decision.path is DecisionPath.JUDGE
    ]
    if count <= 0 or not population:
        return []
    return Random(seed).sample(population, min(count, len(population)))


def _normalized_for_raw(votes: Sequence[Vote], raw_value: str) -> str | None:
    for vote in votes:
        if vote.raw_value == raw_value:
            return vote.normalized_value
    return None


def _matches(vote: Vote, chosen_raw: str, chosen_norm: str | None) -> bool:
    if chosen_norm is not None and vote.normalized_value is not None:
        return vote.normalized_value == chosen_norm
    return vote.raw_value == chosen_raw
