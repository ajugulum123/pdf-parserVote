from pdf_extract_reviewqueue_memory import InMemoryReviewQueue

from pdf_extract_core.adapters.review import ReviewQueue
from pdf_extract_core.models.decision import ReviewDecision
from pdf_extract_core.testing.conformance import ReviewQueueConformance


class TestInMemoryReviewQueue(ReviewQueueConformance):
    def make_review_queue(self) -> ReviewQueue:
        return InMemoryReviewQueue()

    async def resolve(self, queue: ReviewQueue, item_id: str, decision: ReviewDecision) -> None:
        assert isinstance(queue, InMemoryReviewQueue)
        await queue.resolve(
            item_id,
            chosen_value=decision.chosen_value,
            reviewer_id=decision.reviewer_id,
            note=decision.note,
        )
