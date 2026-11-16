"""Anthropic Claude ``LlmProvider`` adapter for pdf-extract.

Exposes :class:`AnthropicLlmProvider`, which conforms structurally to the core
``LlmProvider`` Protocol and is the only place the ``anthropic`` SDK is imported.
"""

from pdf_extract_llm_anthropic.provider import AnthropicLlmProvider

__all__ = ["AnthropicLlmProvider"]
