"""Grounding, judge and human-review results, and the final per-field decision.

Every stored value carries its evidence: which decision path produced it, whether it
was grounded on the page (and where), all the votes, the judge's output if the field
escalated, and the reviewer's decision if a human resolved it.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.models.vote import Vote


class DecisionPath(StrEnum):
    """How a field's final value was reached."""

    ACCEPTED = "accepted"
    JUDGE = "judge"
    HUMAN = "human"
    REJECTED = "rejected"


class GroundingStatus(StrEnum):
    """Whether a value was found literally on the page."""

    FOUND = "found"
    NOT_FOUND = "not_found"


class GroundingResult(BaseModel):
    """Whether (and where) a value appears in the page's text layer or OCR text."""

    model_config = ConfigDict(frozen=True)

    status: GroundingStatus
    page_number: int | None = None
    bbox: BoundingBox | None = None
    snippet: str | None = None
    match_score: float | None = None

    @property
    def found(self) -> bool:
        return self.status is GroundingStatus.FOUND


class JudgeResult(BaseModel):
    """The judge's constrained choice: one candidate value, or ``none``.

    The judge may never introduce a new value; ``chosen_value is None`` means it
    answered ``none`` (or its output was malformed and treated as ``none``).
    """

    model_config = ConfigDict(frozen=True)

    chosen_value: str | None = None
    snippet: str | None = None
    page_number: int | None = None
    bbox: BoundingBox | None = None
    reason: str = ""

    @property
    def chose_none(self) -> bool:
        return self.chosen_value is None


class ReviewDecision(BaseModel):
    """A human reviewer's resolution of one escalated field."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    reviewer_id: str
    chosen_value: str | None
    decided_at: datetime
    note: str = ""


class FieldDecision(BaseModel):
    """The final decision for one field, with its full evidence trail."""

    model_config = ConfigDict(frozen=True)

    field_name: str
    final_value: str | None
    path: DecisionPath
    grounding: GroundingResult
    votes: tuple[Vote, ...]
    judge: JudgeResult | None = None
    review: ReviewDecision | None = None
