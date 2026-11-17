"""The review queue the service bundles must honor the shared ReviewQueue contract.

Reuses ``pdf_extract_core.testing.conformance.ReviewQueueConformance`` against the
recording queue the run registry uses, so the service's suspend/resume seam is held to the
same behavioral contract as every other review-queue adapter.
"""

from pdf_extract_core.adapters.review import ReviewQueue
from pdf_extract_core.models.decision import ReviewDecision
from pdf_extract_core.testing.conformance import ReviewQueueConformance
from pdf_extract_service.runs import _RecordingReviewQueue


class TestRecordingReviewQueue(ReviewQueueConformance):
    def make_review_queue(self) -> ReviewQueue:
        return _RecordingReviewQueue()

    async def resolve(self, queue: ReviewQueue, item_id: str, decision: ReviewDecision) -> None:
        assert isinstance(queue, _RecordingReviewQueue)
        await queue.resolve(
            item_id,
            chosen_value=decision.chosen_value,
            reviewer_id=decision.reviewer_id,
            note=decision.note,
        )
