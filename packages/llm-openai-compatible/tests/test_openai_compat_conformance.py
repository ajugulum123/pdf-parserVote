"""Hold the OpenAI-compatible adapter to the shipped ``LlmProviderConformance`` contract.

The mock transport answers extraction with a full-schema JSON object and judging with
``none``. Two subclasses exercise both voter input modes (text and image) through the same
contract: the Protocol is satisfied, a model version is reported, every schema field is
covered, and the judge never invents a value. No live HTTP is made.
"""

from openai_compat_doubles import StubBlobStore, make_routing_provider

from pdf_extract_core.adapters.llm import LlmProvider
from pdf_extract_core.models.config import InputMode
from pdf_extract_core.testing.conformance import LlmProviderConformance


class TestOpenAICompatTextConformance(LlmProviderConformance):
    def make_llm_provider(self) -> LlmProvider:
        provider, _ = make_routing_provider()
        return provider


class TestOpenAICompatImageConformance(LlmProviderConformance):
    def input_mode(self) -> InputMode:
        return "image"

    def make_llm_provider(self) -> LlmProvider:
        provider, _ = make_routing_provider(blob_store=StubBlobStore())
        return provider
