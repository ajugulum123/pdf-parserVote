"""Human corrections captured as training and evaluation data.

Every field a reviewer resolves is a labeled example: the candidates the machine proposed,
the value a human chose, and who chose it. :func:`collect_corrections` extracts those from an
:class:`~pdf_extract_core.models.audit.AuditRecord` as typed :class:`HumanCorrection` records,
so they can be stored and replayed for evaluation without re-deriving them from the raw audit.
The reviewer's identity is kept (it is part of the evidence trail); no other document content
is pulled in beyond the field, its candidates and the votes behind them.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import DecisionPath, FieldDecision
from pdf_extract_core.models.vote import Vote


class HumanCorrection(BaseModel):
    """One reviewer decision, shaped for training and evaluation use."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    field_name: str
    candidates: tuple[str, ...]
    chosen_value: str | None
    reviewer_id: str
    decided_at: datetime
    note: str = ""
    page_number: int | None = None
    votes: tuple[Vote, ...] = ()


def collect_corrections(audit: AuditRecord) -> tuple[HumanCorrection, ...]:
    """Extract every human-resolved field in ``audit`` as a :class:`HumanCorrection`."""
    return tuple(
        _correction(audit.document_id, decision)
        for decision in audit.field_decisions
        if decision.path is DecisionPath.HUMAN and decision.review is not None
    )


def _correction(document_id: str, decision: FieldDecision) -> HumanCorrection:
    review = decision.review
    assert review is not None  # guarded by the caller's filter
    return HumanCorrection(
        document_id=document_id,
        field_name=decision.field_name,
        candidates=_candidate_values(decision.votes),
        chosen_value=review.chosen_value,
        reviewer_id=review.reviewer_id,
        decided_at=review.decided_at,
        note=review.note,
        page_number=_page_number(decision),
        votes=decision.votes,
    )


def _candidate_values(votes: tuple[Vote, ...]) -> tuple[str, ...]:
    """Distinct raw values the voters proposed, deduped by normalized value, in order."""
    seen: set[str] = set()
    out: list[str] = []
    for vote in votes:
        if vote.raw_value is None or vote.normalized_value is None:
            continue
        if vote.normalized_value in seen:
            continue
        seen.add(vote.normalized_value)
        out.append(vote.raw_value)
    return tuple(out)


def _page_number(decision: FieldDecision) -> int | None:
    if decision.grounding.page_number is not None:
        return decision.grounding.page_number
    for vote in decision.votes:
        if vote.page_number is not None:
            return vote.page_number
    return None
