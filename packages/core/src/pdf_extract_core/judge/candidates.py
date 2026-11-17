"""Build the anonymized, shuffled candidate set shown to the judge.

The judge must not see which voter produced a value, how many voters agreed, or the order
the pipeline collected them. :func:`build_candidates` deduplicates the votes by their
normalized value, shuffles the survivors (seedable for tests), and only then assigns opaque
``cand-N`` ids, so neither the id nor the order leaks a source. It also returns the grounding
result aligned to each candidate and a ``sources_by_value`` map kept on the pipeline side (never
shown to the judge) so the audit trail can record which original source a judge pick came from.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from random import Random

from pdf_extract_core.adapters.llm import JudgeCandidate
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus
from pdf_extract_core.models.vote import Vote, VoteSource

_NOT_FOUND = GroundingResult(status=GroundingStatus.NOT_FOUND)


@dataclass(frozen=True)
class JudgeContext:
    """Everything the judge call and the audit trail need for one escalated field.

    ``candidates`` and ``grounding`` are index-aligned and already shuffled; ids are opaque.
    ``sources_by_value`` maps a candidate's raw value to the voter sources that proposed it
    and is for the audit record only — it is never passed to the judge.
    """

    candidates: tuple[JudgeCandidate, ...]
    grounding: tuple[GroundingResult, ...]
    sources_by_value: Mapping[str, tuple[VoteSource, ...]] = field(default_factory=dict)


def build_candidates(
    votes: Iterable[Vote],
    grounding_by_value: Mapping[str, GroundingResult],
    *,
    seed: int | None = None,
) -> JudgeContext:
    """Deduplicate, shuffle and anonymize the voted values into a :class:`JudgeContext`.

    ``grounding_by_value`` is keyed by normalized value (as produced by the voting gate).
    Dedup is by normalized value, keeping the first raw surface form; every source that
    shares a normalized value is credited in ``sources_by_value``.
    """
    order: list[str] = []  # normalized values, first-seen order
    raw_by_norm: dict[str, str] = {}
    sources: dict[str, list[VoteSource]] = {}
    for vote in votes:
        norm = vote.normalized_value
        if norm is None or vote.raw_value is None:
            continue
        if norm not in raw_by_norm:
            order.append(norm)
            raw_by_norm[norm] = vote.raw_value
            sources[norm] = []
        sources[norm].append(vote.source)

    rows = [
        (raw_by_norm[norm], grounding_by_value.get(norm, _NOT_FOUND), tuple(sources[norm]))
        for norm in order
    ]
    Random(seed).shuffle(rows)

    candidates = tuple(
        JudgeCandidate(candidate_id=f"cand-{index}", value=raw)
        for index, (raw, _grounding, _srcs) in enumerate(rows)
    )
    grounding = tuple(result for _raw, result, _srcs in rows)
    sources_by_value = {raw: srcs for raw, _result, srcs in rows}
    return JudgeContext(
        candidates=candidates, grounding=grounding, sources_by_value=sources_by_value
    )
