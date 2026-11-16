import asyncio

import pytest
from pdf_extract_reviewqueue_memory import InMemoryReviewQueue, ReviewPending

from pdf_extract_core.testing import samples


def test_enqueue_returns_item_id() -> None:
    async def check() -> None:
        queue = InMemoryReviewQueue()
        item = samples.make_review_item()
        assert await queue.enqueue(item) == item.item_id
        assert queue.pending_ids() == (item.item_id,)

    asyncio.run(check())


def test_enqueue_is_idempotent() -> None:
    async def check() -> None:
        queue = InMemoryReviewQueue()
        item = samples.make_review_item()
        await queue.enqueue(item)
        await queue.enqueue(item)
        assert queue.pending_ids() == (item.item_id,)

    asyncio.run(check())


def test_resolve_records_decision_and_reviewer() -> None:
    async def check() -> None:
        queue = InMemoryReviewQueue()
        item = samples.make_review_item()
        await queue.enqueue(item)
        decision = await queue.resolve(
            item.item_id, chosen_value="INV-42", reviewer_id="alice", note="checked"
        )
        assert decision.chosen_value == "INV-42"
        assert decision.reviewer_id == "alice"
        assert decision.note == "checked"
        assert decision.item_id == item.item_id
        assert queue.pending_ids() == ()
        got = await queue.await_decision(item.item_id)
        assert got == decision

    asyncio.run(check())


def test_resolve_before_await() -> None:
    async def check() -> None:
        queue = InMemoryReviewQueue()
        item = samples.make_review_item()
        await queue.enqueue(item)
        await queue.resolve(item.item_id, chosen_value=None, reviewer_id="bob")
        got = await queue.await_decision(item.item_id, timeout=1.0)
        assert got.chosen_value is None

    asyncio.run(check())


def test_await_times_out_while_pending() -> None:
    async def check() -> None:
        queue = InMemoryReviewQueue()
        item = samples.make_review_item()
        await queue.enqueue(item)
        with pytest.raises(ReviewPending) as excinfo:
            await queue.await_decision(item.item_id, timeout=0.01)
        assert excinfo.value.item_id == item.item_id

    asyncio.run(check())


def test_await_unknown_item_is_pending() -> None:
    async def check() -> None:
        queue = InMemoryReviewQueue()
        with pytest.raises(ReviewPending):
            await queue.await_decision("never-enqueued", timeout=0.01)

    asyncio.run(check())


def test_resolve_unknown_item_raises_keyerror() -> None:
    async def check() -> None:
        queue = InMemoryReviewQueue()
        with pytest.raises(KeyError):
            await queue.resolve("ghost", chosen_value="x", reviewer_id="r")

    asyncio.run(check())


def test_first_decision_wins() -> None:
    async def check() -> None:
        queue = InMemoryReviewQueue()
        item = samples.make_review_item()
        await queue.enqueue(item)
        first = await queue.resolve(item.item_id, chosen_value="INV-42", reviewer_id="a")
        second = await queue.resolve(item.item_id, chosen_value="INV-99", reviewer_id="b")
        assert second == first
        assert second.chosen_value == "INV-42"

    asyncio.run(check())


def test_concurrent_awaiter_is_woken_by_resolve() -> None:
    async def check() -> None:
        queue = InMemoryReviewQueue()
        item = samples.make_review_item()
        await queue.enqueue(item)

        async def resolver() -> None:
            await asyncio.sleep(0.01)
            await queue.resolve(item.item_id, chosen_value="INV-42", reviewer_id="a")

        got, _ = await asyncio.gather(queue.await_decision(item.item_id, timeout=1.0), resolver())
        assert got.chosen_value == "INV-42"

    asyncio.run(check())
