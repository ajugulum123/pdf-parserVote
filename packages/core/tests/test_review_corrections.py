"""Human corrections extracted from the audit record as training/eval data."""

from datetime import UTC, datetime

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import (
    DecisionPath,
    FieldDecision,
    GroundingResult,
    GroundingStatus,
    ReviewDecision,
)
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.review.corrections import collect_corrections
from pdf_extract_core.testing import samples

_NOW = datetime(2026, 1, 16, tzinfo=UTC)


def _human_decision() -> FieldDecision:
    return FieldDecision(
        field_name="vendor",
        final_value="Acme Corporation",
        path=DecisionPath.HUMAN,
        grounding=GroundingResult(status=GroundingStatus.FOUND, page_number=2, snippet="Acme"),
        votes=(
            Vote.abstain(VoteSource.PARSER, "no parser"),
            Vote.value(VoteSource.LLM_A, "Acme Corp", "acme corp", page_number=2),
            Vote.value(VoteSource.LLM_B, "Acme Corporation", "acme corporation", page_number=2),
        ),
        review=ReviewDecision(
            item_id="d:vendor",
            reviewer_id="reviewer-7",
            chosen_value="Acme Corporation",
            decided_at=_NOW,
            note="confirmed against the letterhead",
        ),
    )


def _accepted_decision() -> FieldDecision:
    return FieldDecision(
        field_name="total",
        final_value="1250",
        path=DecisionPath.ACCEPTED,
        grounding=GroundingResult(status=GroundingStatus.FOUND),
        votes=(Vote.value(VoteSource.LLM_A, "$1,250.00", "1250"),),
    )


def _audit(decisions: tuple[FieldDecision, ...]) -> AuditRecord:
    return AuditRecord(
        document_id="sha256:doc",
        client_id="c",
        versions=samples.make_version_info(),
        field_decisions=decisions,
        started_at=_NOW,
        finished_at=_NOW,
    )


def test_collects_only_human_resolved_fields() -> None:
    corrections = collect_corrections(_audit((_accepted_decision(), _human_decision())))
    assert len(corrections) == 1
    assert corrections[0].field_name == "vendor"


def test_correction_captures_decision_and_identity() -> None:
    correction = collect_corrections(_audit((_human_decision(),)))[0]
    assert correction.document_id == "sha256:doc"
    assert correction.chosen_value == "Acme Corporation"
    assert correction.reviewer_id == "reviewer-7"
    assert correction.decided_at == _NOW
    assert correction.note == "confirmed against the letterhead"
    assert correction.page_number == 2


def test_correction_candidates_are_the_voted_values() -> None:
    correction = collect_corrections(_audit((_human_decision(),)))[0]
    assert correction.candidates == ("Acme Corp", "Acme Corporation")
    assert len(correction.votes) == 3


def test_no_corrections_when_nothing_human() -> None:
    assert collect_corrections(_audit((_accepted_decision(),))) == ()
