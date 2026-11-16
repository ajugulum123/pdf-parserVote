"""An asyncio-based, in-memory :class:`~pdf_extract_core.adapters.review.ReviewQueue`.

Fields are enqueued for a human, a reviewer resolves them later, and callers await the
decision with an optional timeout. State lives in process memory only — this adapter is
for tests and single-process development; a durable queue ships in a later phase.

Stdlib only.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime

from pdf_extract_core.adapters.review import ReviewItem
from pdf_extract_core.models.decision import ReviewDecision


class ReviewPending(Exception):
    """Raised when a decision is not available within the requested timeout.

    Also raised when awaiting an ``item_id`` that was never enqueued: there is nothing
    pending to wait on.
    """

    def __init__(self, item_id: str) -> None:
        super().__init__(f"review {item_id!r} is still pending")
        self.item_id = item_id


@dataclass
class _Slot:
    """One enqueued item, its readiness signal and (once resolved) its decision."""

    item: ReviewItem
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    decision: ReviewDecision | None = None


class InMemoryReviewQueue:
    """In-memory review queue backed by per-item :class:`asyncio.Event` signals."""

    def __init__(self) -> None:
        self._slots: dict[str, _Slot] = {}
        self._lock = asyncio.Lock()

    async def enqueue(self, item: ReviewItem) -> str:
        """Enqueue ``item`` for review and return its ``item_id``.

        Re-enqueuing an id that is already pending is idempotent: the existing slot (and
        any awaiters) are kept.
        """
        async with self._lock:
            if item.item_id not in self._slots:
                self._slots[item.item_id] = _Slot(item=item)
            return item.item_id

    async def resolve(
        self,
        item_id: str,
        *,
        chosen_value: str | None,
        reviewer_id: str,
        note: str = "",
    ) -> ReviewDecision:
        """Record a reviewer's decision for ``item_id`` and wake any awaiters.

        The first decision wins; resolving an already-resolved item returns the stored
        decision unchanged. Raises :class:`KeyError` for an unknown item.
        """
        async with self._lock:
            slot = self._slots.get(item_id)
            if slot is None:
                raise KeyError(item_id)
            if slot.decision is None:
                slot.decision = ReviewDecision(
                    item_id=item_id,
                    reviewer_id=reviewer_id,
                    chosen_value=chosen_value,
                    decided_at=datetime.now(UTC),
                    note=note,
                )
                slot.ready.set()
            return slot.decision

    async def await_decision(self, item_id: str, timeout: float | None = None) -> ReviewDecision:
        """Wait for and return the reviewer's decision for ``item_id``.

        Waits up to ``timeout`` seconds (indefinitely when ``None``). Raises
        :class:`ReviewPending` if the timeout elapses first or the item is unknown.
        """
        slot = self._slots.get(item_id)
        if slot is None:
            raise ReviewPending(item_id)
        try:
            await asyncio.wait_for(slot.ready.wait(), timeout)
        except TimeoutError as exc:
            raise ReviewPending(item_id) from exc
        assert slot.decision is not None  # ready is only set once a decision is stored
        return slot.decision

    def pending_ids(self) -> tuple[str, ...]:
        """Ids of items enqueued but not yet resolved (handy for tests and dashboards)."""
        return tuple(k for k, s in self._slots.items() if s.decision is None)
