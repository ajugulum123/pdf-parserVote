"""Map an OpenAI-compatible ``usage`` block onto the core :class:`TokenUsage`.

The chat-completions response reports ``prompt_tokens`` and ``completion_tokens``. Some
servers also report cached prompt tokens under ``prompt_tokens_details.cached_tokens``
(OpenAI's shape); when present those are recorded as ``cached_tokens`` and subtracted
from the billed input count, mirroring how the other adapters account for cache reads.
All reads are defensive — a hand-written or minimal server response may omit any field.
"""

from collections.abc import Mapping

from pdf_extract_core.adapters.llm import TokenUsage


def _int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def to_token_usage(usage: object) -> TokenUsage:
    """Build a :class:`TokenUsage` from a chat-completions ``usage`` mapping."""
    if not isinstance(usage, Mapping):
        return TokenUsage()
    prompt = _int(usage.get("prompt_tokens"))
    completion = _int(usage.get("completion_tokens"))
    cached = 0
    details = usage.get("prompt_tokens_details")
    if isinstance(details, Mapping):
        cached = _int(details.get("cached_tokens"))
    # Record uncached input only, so cached + input never double-counts the prompt.
    input_tokens = prompt - cached if prompt >= cached else prompt
    return TokenUsage(input_tokens=input_tokens, output_tokens=completion, cached_tokens=cached)
