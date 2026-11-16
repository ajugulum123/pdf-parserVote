"""Hold the Anthropic adapter to the shipped ``LlmProviderConformance`` contract.

The injected client answers extraction calls with a full-schema JSON object and judge
calls with ``none``; the suite checks the adapter satisfies the Protocol, reports a model
version, covers every schema field, and never invents a judge value.
"""

from typing import Any, cast

from anthropic import AsyncAnthropic
from anthropic_doubles import FakeMessage, make_response

from pdf_extract_core.adapters.llm import LlmProvider
from pdf_extract_core.testing.conformance import LlmProviderConformance
from pdf_extract_llm_anthropic import AnthropicLlmProvider


class _RoutingClient:
    """Returns an extract- or judge-shaped reply based on the request's system prompt."""

    def __init__(self) -> None:
        self.messages = self

    async def create(self, **kwargs: Any) -> FakeMessage:
        system_text = kwargs["system"][0]["text"]
        if "adjudicate" in system_text:
            return make_response('"candidate_id": null, "reason": "none"}')
        return make_response('"invoice_number": "INV-42", "total": "$1,250.00", "notes": null}')


class TestAnthropicConformance(LlmProviderConformance):
    def make_llm_provider(self) -> LlmProvider:
        return AnthropicLlmProvider(
            model_name="claude-sonnet-5-5",
            prompt_version="extract-v1",
            client=cast(AsyncAnthropic, _RoutingClient()),
        )
