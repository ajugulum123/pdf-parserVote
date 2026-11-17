"""Test doubles for the Anthropic client — no live calls are ever made.

``FakeAnthropic`` records every ``messages.create`` kwargs call and returns canned,
Message-shaped responses (real :class:`TextBlock` content so the provider's
``isinstance`` text extraction runs, and a duck-typed usage object). Tests assert on the
recorded request (cacheable system block, no tools, delimited untrusted text) and on how
the provider maps the response.
"""

from dataclasses import dataclass, field
from typing import Any

from anthropic.types import TextBlock
from anthropic.types.messages import MessageBatchIndividualResponse


@dataclass
class FakeUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0


@dataclass
class FakeMessage:
    content: list[TextBlock]
    usage: FakeUsage


def make_response(
    text: str,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_read_input_tokens: int = 0,
    cache_creation_input_tokens: int = 0,
) -> FakeMessage:
    """Build a canned response whose reply body (after the forced ``{``) is ``text``."""
    return FakeMessage(
        content=[TextBlock(type="text", text=text, citations=None)],
        usage=FakeUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cache_read_input_tokens=cache_read_input_tokens,
            cache_creation_input_tokens=cache_creation_input_tokens,
        ),
    )


class _FakeMessages:
    def __init__(self, parent: "FakeAnthropic") -> None:
        self._parent = parent

    async def create(self, **kwargs: Any) -> FakeMessage:
        self._parent.calls.append(kwargs)
        responses = self._parent.responses
        index = min(len(self._parent.calls) - 1, len(responses) - 1)
        return responses[index]


@dataclass
class FakeAnthropic:
    """A stand-in for :class:`anthropic.AsyncAnthropic` that records requests."""

    responses: list[FakeMessage]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.messages = _FakeMessages(self)


# --------------------------------------------------------------------------- #
# Batch doubles (Message Batches API) — no live calls.
# --------------------------------------------------------------------------- #
def make_individual_response(
    custom_id: str,
    text: str | None = None,
    *,
    error_type: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> MessageBatchIndividualResponse:
    """Build one batch result row: a succeeded message, or a non-succeeded result type.

    ``text`` is the reply body *after* the forced ``{`` prefill (so the parsed object is
    ``"{" + text``). Pass ``error_type`` instead (``errored`` / ``canceled`` / ``expired``)
    to build a non-succeeded row.
    """
    if error_type is not None:
        payload: dict[str, Any] = {"custom_id": custom_id, "result": {"type": error_type}}
        if error_type == "errored":
            payload["result"]["error"] = {
                "type": "error",
                "error": {"type": "invalid_request_error", "message": "bad"},
            }
        return MessageBatchIndividualResponse.model_validate(payload)
    return MessageBatchIndividualResponse.model_validate(
        {
            "custom_id": custom_id,
            "result": {
                "type": "succeeded",
                "message": {
                    "id": f"msg_{custom_id}",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-sonnet-5-5",
                    "content": [{"type": "text", "text": text or "", "citations": None}],
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
                },
            },
        }
    )


@dataclass
class _FakeBatch:
    id: str
    processing_status: str = "ended"


class _FakeBatches:
    def __init__(self, results: list[MessageBatchIndividualResponse]) -> None:
        self._results = results
        self.created: list[list[dict[str, Any]]] = []

    async def create(self, *, requests: Any) -> _FakeBatch:
        self.created.append(list(requests))
        return _FakeBatch(id="batch_fake")

    async def retrieve(self, batch_id: str) -> _FakeBatch:
        return _FakeBatch(id=batch_id)

    async def results(self, batch_id: str) -> "_AsyncResults":
        return _AsyncResults(self._results)


class _AsyncResults:
    def __init__(self, rows: list[MessageBatchIndividualResponse]) -> None:
        self._rows = rows

    def __aiter__(self) -> "_AsyncResults":
        self._it = iter(self._rows)
        return self

    async def __anext__(self) -> MessageBatchIndividualResponse:
        try:
            return next(self._it)
        except StopIteration:
            raise StopAsyncIteration from None


class _FakeBatchMessages:
    def __init__(self, batches: _FakeBatches) -> None:
        self.batches = batches


@dataclass
class FakeAnthropicBatch:
    """A stand-in exposing ``messages.batches`` for the batch submitter."""

    results: list[MessageBatchIndividualResponse] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._batches = _FakeBatches(self.results)
        self.messages = _FakeBatchMessages(self._batches)

    @property
    def created(self) -> list[list[dict[str, Any]]]:
        return self._batches.created
