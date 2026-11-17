"""The run registry: start a pipeline run, surface its state, resolve human review.

Each run drives :func:`pdf_extract_core.pipeline.run` on a background :class:`asyncio.Task`.
The core blocks inside that call on ``ReviewQueue.await_decision`` whenever a field falls
through to a human — that block is the suspend point. The registry reports the run as
``awaiting_review`` while a review is pending, and resolving it (via the real
:class:`InMemoryReviewQueue`) lets the background task resume to completion. This is the
seam the Mastra workflow suspends and resumes on.
"""

import asyncio
import base64
import uuid
from dataclasses import dataclass, field

from pdf_extract_reviewqueue_memory import InMemoryReviewQueue

from pdf_extract_core import AuditRecord, ReviewItem
from pdf_extract_core.pipeline import run as run_pipeline
from pdf_extract_service.deps import build_keyless_deps
from pdf_extract_service.models import ProviderScript, RunRequest, RunState, RunStatus

_SETTLE_TIMEOUT_S = 10.0
_SETTLE_POLL_S = 0.01


class ReviewNotPendingError(Exception):
    """Raised when a review submission names an item that is not awaiting a decision."""

    def __init__(self, item_id: str) -> None:
        super().__init__(f"review item {item_id!r} is not pending for this run")
        self.item_id = item_id


class _RecordingReviewQueue(InMemoryReviewQueue):
    """An :class:`InMemoryReviewQueue` that also keeps the enqueued items.

    The base queue exposes only pending *ids*; the HTTP layer needs the full
    :class:`ReviewItem` (candidates, crop key, page) to show a reviewer, so this records
    each item as it is enqueued. It still conforms to the ``ReviewQueue`` protocol.
    """

    def __init__(self) -> None:
        super().__init__()
        self.items: dict[str, ReviewItem] = {}

    async def enqueue(self, item: ReviewItem) -> str:
        self.items[item.item_id] = item
        return await super().enqueue(item)

    def pending_items(self) -> tuple[ReviewItem, ...]:
        return tuple(self.items[item_id] for item_id in self.pending_ids())


@dataclass
class _Run:
    run_id: str
    document_id: str
    queue: _RecordingReviewQueue
    task: asyncio.Task[AuditRecord]


@dataclass
class RunManager:
    """In-process registry of pipeline runs for a single service instance."""

    _runs: dict[str, _Run] = field(default_factory=dict)

    async def start(self, request: RunRequest) -> RunState:
        """Start a run for ``request`` and return its settled state."""
        run_id = uuid.uuid4().hex
        queue = _RecordingReviewQueue()
        script = request.providers or ProviderScript()
        ruleset = request.ruleset.to_core() if request.ruleset is not None else None
        deps, blob = build_keyless_deps(script, queue, ruleset)
        for key, encoded in request.blobs.items():
            await blob.put(key, base64.b64decode(encoded), "application/octet-stream")
        task: asyncio.Task[AuditRecord] = asyncio.create_task(
            run_pipeline(request.document, request.schema_, deps)
        )
        run = _Run(run_id=run_id, document_id=request.document.document_id, queue=queue, task=task)
        self._runs[run_id] = run
        await self._settle(run)
        return self._state(run)

    def get(self, run_id: str) -> RunState | None:
        """Return the current state of ``run_id``, or ``None`` if unknown."""
        run = self._runs.get(run_id)
        return self._state(run) if run is not None else None

    async def submit_review(
        self, run_id: str, item_id: str, chosen_value: str | None, reviewer_id: str, note: str
    ) -> RunState | None:
        """Resolve a pending review item and return the run's new settled state.

        Returns ``None`` when the run is unknown. Raises :class:`ReviewNotPendingError`
        when the item is not currently awaiting a decision (unknown or already resolved).
        """
        run = self._runs.get(run_id)
        if run is None:
            return None
        if item_id not in run.queue.pending_ids():
            raise ReviewNotPendingError(item_id)
        await run.queue.resolve(
            item_id, chosen_value=chosen_value, reviewer_id=reviewer_id, note=note
        )
        await self._settle(run)
        return self._state(run)

    async def _settle(self, run: _Run) -> None:
        """Wait until the task completes or a review becomes pending (bounded)."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _SETTLE_TIMEOUT_S
        while not run.task.done() and not run.queue.pending_ids():
            if loop.time() >= deadline:
                return
            await asyncio.sleep(_SETTLE_POLL_S)

    def _state(self, run: _Run) -> RunState:
        if not run.task.done():
            pending = run.queue.pending_items()
            if pending:
                return RunState(
                    run_id=run.run_id,
                    status=RunStatus.AWAITING_REVIEW,
                    pending_reviews=pending,
                )
            return RunState(run_id=run.run_id, status=RunStatus.RUNNING)
        if run.task.cancelled():
            return RunState(run_id=run.run_id, status=RunStatus.FAILED, error="run cancelled")
        exc = run.task.exception()
        if exc is not None:
            return RunState(
                run_id=run.run_id,
                status=RunStatus.FAILED,
                error=f"{type(exc).__name__}: {exc}",
            )
        return RunState(run_id=run.run_id, status=RunStatus.COMPLETED, audit=run.task.result())
