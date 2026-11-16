"""Map the Anthropic SDK's token accounting onto the core ``TokenUsage``.

Anthropic reports uncached input (``input_tokens``), cache writes
(``cache_creation_input_tokens``) and cache reads (``cache_read_input_tokens``)
separately. The core records three counts, so cache *reads* become ``cached_tokens``
and everything else billed as input (uncached input plus cache writes) becomes
``input_tokens``. Reads are defensive: a hand-written test response may omit the
cache fields entirely.
"""

from typing import Protocol

from pdf_extract_core.adapters.llm import TokenUsage


class _UsageLike(Protocol):
    input_tokens: int
    output_tokens: int


def _opt_int(usage: object, name: str) -> int:
    value = getattr(usage, name, None)
    return int(value) if isinstance(value, int) else 0


def to_token_usage(usage: _UsageLike | None) -> TokenUsage:
    """Build a :class:`TokenUsage` from an Anthropic ``Message.usage`` object."""
    if usage is None:
        return TokenUsage()
    cache_read = _opt_int(usage, "cache_read_input_tokens")
    cache_write = _opt_int(usage, "cache_creation_input_tokens")
    return TokenUsage(
        input_tokens=int(usage.input_tokens) + cache_write,
        output_tokens=int(usage.output_tokens),
        cached_tokens=cache_read,
    )
