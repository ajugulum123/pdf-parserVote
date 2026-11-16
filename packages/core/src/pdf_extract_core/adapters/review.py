"""The human review queue adapter interface.

When a field cannot be resolved by the gates, it is enqueued for a human. The reviewer
sees only the field, its candidate values and a page crop — never the whole document.
The document stays pending until the review returns. An in-memory adapter ships first.
Both methods are async: enqueue is I/O and awaiting a decision blocks on a human.
"""

from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.decision import ReviewDecision


class ReviewItem(BaseModel):
    """One field escalated to human review, with just enough context to decide."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    document_id: str
    field_name: str
    candidates: tuple[str, ...] = Field(default_factory=tuple)
    crop_key: str | None = None
    page_number: int | None = None


@runtime_checkable
class ReviewQueue(Protocol):
    """Enqueues fields for human review and returns the decisions."""

    async def enqueue(self, item: ReviewItem) -> str:
        """Enqueue ``item`` for review and return its ``item_id``."""
        ...

    async def await_decision(self, item_id: str) -> ReviewDecision:
        """Wait for and return the reviewer's decision for ``item_id``."""
        ...
