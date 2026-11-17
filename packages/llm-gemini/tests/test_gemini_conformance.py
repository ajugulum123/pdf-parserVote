"""Hold GeminiLlmProvider to the shared LlmProvider conformance contract.

Image mode is exercised here (Gemini is the image-mode voter). The adapter is driven by
a fake transport and a blob store preloaded with the sample page's image, so no live
call is made.
"""

from gemini_fakes import FakeTransport, PreloadedBlobStore

from pdf_extract_core.models.config import InputMode, ModelSpec
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.conformance import LlmProviderConformance
from pdf_extract_llm_gemini.provider import GeminiLlmProvider


class TestGeminiLlmProvider(LlmProviderConformance):
    def input_mode(self) -> InputMode:
        return "image"

    def make_llm_provider(self) -> GeminiLlmProvider:
        page = samples.make_page()
        assert page.image_key is not None
        # Preload the sample page image the conformance extract test will request.
        blob = PreloadedBlobStore({page.image_key: b"PNG-BYTES"})
        spec = ModelSpec(
            provider="google",
            model_name="gemini-test",
            prompt_version="extract-v1",
            input_mode="image",
        )
        return GeminiLlmProvider(spec, transport=FakeTransport(judge_id="c1"), blob_store=blob)


def test_version_exposed() -> None:
    import pdf_extract_llm_gemini

    assert pdf_extract_llm_gemini.__version__ == "0.1.0"
