"""Anthropic Claude ``LlmProvider`` adapter for pdf-extract.

Exposes :class:`AnthropicLlmProvider`, which conforms structurally to the core
``LlmProvider`` Protocol, and :class:`AnthropicBatchSubmitter` for batched (50%-cheaper)
extraction. Both carry the cacheable system block so prompt caching applies. This package
is the only place the ``anthropic`` SDK is imported.
"""

from pdf_extract_llm_anthropic.batch import AnthropicBatchSubmitter, BatchResults
from pdf_extract_llm_anthropic.provider import AnthropicLlmProvider

__all__ = ["AnthropicBatchSubmitter", "AnthropicLlmProvider", "BatchResults"]
