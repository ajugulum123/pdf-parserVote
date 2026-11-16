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
