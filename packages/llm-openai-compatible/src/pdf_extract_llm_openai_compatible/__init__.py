"""OpenAI-compatible ``LlmProvider`` adapter for pdf-extract.

Exposes :class:`OpenAICompatibleLlmProvider`, which conforms structurally to the core
``LlmProvider`` Protocol and talks to any OpenAI-compatible ``/v1/chat/completions``
endpoint (vLLM, Ollama, LM Studio, …). This is the self-hosted / hybrid deployment path:
open-weight models serving voters and/or the judge so documents never leave the network.
This package is the only place the HTTP client for that endpoint is constructed.
"""

from pdf_extract_llm_openai_compatible.env import (
    ENV_API_KEY,
    ENV_BASE_URL,
    EndpointConfig,
    load_endpoint_config,
)
from pdf_extract_llm_openai_compatible.provider import OpenAICompatibleLlmProvider

__all__ = [
    "ENV_API_KEY",
    "ENV_BASE_URL",
    "EndpointConfig",
    "OpenAICompatibleLlmProvider",
    "load_endpoint_config",
]
