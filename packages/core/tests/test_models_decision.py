from datetime import UTC, datetime

from pdf_extract_core.models.decision import (
    DecisionPath,
    FieldDecision,
    GroundingResult,
    GroundingStatus,
    JudgeResult,
    ReviewDecision,
)
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.models.vote import Vote, VoteSource


def test_grounding_found_helper() -> None:
    found = GroundingResult(
        status=GroundingStatus.FOUND,
        page_number=1,
        bbox=BoundingBox(x0=0, y0=0, x1=1, y1=1),
        snippet="INV-42",
        match_score=0.99,
    )
    assert found.found is True
    not_found = GroundingResult(status=GroundingStatus.NOT_FOUND)
    assert not_found.found is False
    assert not_found.page_number is None


def test_judge_result_chose_none() -> None:
    assert JudgeResult(chosen_value=None).chose_none is True
    assert JudgeResult(chosen_value="INV-42").chose_none is False


def test_review_decision_fields() -> None:
    decision = ReviewDecision(
        item_id="r1",
        reviewer_id="alice",
        chosen_value="INV-42",
        decided_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    assert decision.note == ""
    assert decision.chosen_value == "INV-42"


def test_field_decision_full_trail() -> None:
    votes = (
        Vote.abstain(VoteSource.PARSER, "no parser"),
        Vote.value(VoteSource.LLM_A, "INV-42", "inv-42"),
        Vote.value(VoteSource.LLM_B, "INV-42", "inv-42"),
    )
    decision = FieldDecision(
        field_name="invoice_number",
        final_value="inv-42",
        path=DecisionPath.ACCEPTED,
        grounding=GroundingResult(status=GroundingStatus.FOUND, page_number=1),
        votes=votes,
    )
    assert decision.judge is None
    assert decision.review is None
    assert len(decision.votes) == 3
    assert decision.path is DecisionPath.ACCEPTED


def test_decision_path_values() -> None:
    assert {p.value for p in DecisionPath} == {"accepted", "judge", "human", "rejected"}
