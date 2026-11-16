"""Tests for GeminiLlmProvider: input modes, usage, judge and error paths."""

import asyncio

import pytest
from gemini_fakes import FakeTransport, has_image, text_of

from pdf_extract_core.models.config import ModelSpec
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus
from pdf_extract_core.testing import samples
from pdf_extract_core.testing.fakes import FakeBlobStore
from pdf_extract_llm_gemini import prompts
from pdf_extract_llm_gemini.provider import GeminiLlmProvider
from pdf_extract_llm_gemini.transport import ImagePart

_SPEC = ModelSpec(
    provider="google",
    model_name="gemini-test",
    prompt_version="extract-v1",
    input_mode="image",
)


def _provider(transport: FakeTransport, blob: FakeBlobStore | None = None) -> GeminiLlmProvider:
    return GeminiLlmProvider(_SPEC, transport=transport, blob_store=blob)


def test_model_version_reports_role_and_model() -> None:
    version = _provider(FakeTransport()).model_version()
    assert version.role == "llm_b"
    assert version.provider == "google"
    assert version.model_name == "gemini-test"
    assert version.prompt_version == "extract-v1"


def test_extract_text_mode_sends_page_text_and_no_image() -> None:
    async def check() -> None:
        transport = FakeTransport()
        provider = _provider(transport)
        schema = samples.make_schema()
        result = await provider.extract(samples.make_page(), schema, "text")
        assert set(result.values) == set(schema.field_names)
        assert transport.last.model == "gemini-test"
        assert transport.last.system_instruction == prompts.EXTRACT_SYSTEM_INSTRUCTION
        assert not has_image(transport.last.parts)
        assert "Invoice INV-42" in text_of(transport.last.parts)

    asyncio.run(check())


def test_extract_image_mode_fetches_image_from_blob_store() -> None:
    async def check() -> None:
        transport = FakeTransport()
        blob = FakeBlobStore()
        page = samples.make_page()
        assert page.image_key is not None
        await blob.put(page.image_key, b"PNG-BYTES", "image/png")
        provider = _provider(transport, blob)
        result = await provider.extract(page, samples.make_schema(), "image")
        assert set(result.values) == set(samples.make_schema().field_names)
        images = [p for p in transport.last.parts if isinstance(p, ImagePart)]
        assert images and images[0].data == b"PNG-BYTES"

    asyncio.run(check())


def test_extract_reports_token_usage() -> None:
    async def check() -> None:
        provider = _provider(FakeTransport())
        result = await provider.extract(samples.make_page(), samples.make_schema(), "text")
        assert result.usage.input_tokens == 1200
        assert result.usage.output_tokens == 60
        assert result.usage.cached_tokens == 10

    asyncio.run(check())


def test_extract_image_mode_without_blob_store_raises() -> None:
    async def check() -> None:
        provider = _provider(FakeTransport())  # no blob store
        with pytest.raises(ValueError, match="blob_store"):
            await provider.extract(samples.make_page(), samples.make_schema(), "image")

    asyncio.run(check())


def test_extract_image_mode_without_image_key_raises() -> None:
    async def check() -> None:
        page = samples.make_page().model_copy(update={"image_key": None})
        provider = _provider(FakeTransport(), FakeBlobStore())
        with pytest.raises(ValueError, match="image_key"):
            await provider.extract(page, samples.make_schema(), "image")

    asyncio.run(check())


def test_judge_sends_crop_image_and_maps_choice() -> None:
    async def check() -> None:
        transport = FakeTransport(judge_id="c1")
        provider = _provider(transport)
        candidates = samples.make_judge_candidates()
        grounding = [GroundingResult(status=GroundingStatus.NOT_FOUND) for _ in candidates]
        output = await provider.judge(candidates, b"CROP", grounding)
        assert output.result.chosen_value == candidates[0].value
        assert output.usage.input_tokens == 1200
        images = [p for p in transport.last.parts if isinstance(p, ImagePart)]
        assert images and images[0].data == b"CROP"
        assert transport.last.system_instruction == prompts.JUDGE_SYSTEM_INSTRUCTION

    asyncio.run(check())


def test_judge_unknown_choice_yields_none() -> None:
    async def check() -> None:
        transport = FakeTransport(judge_id="does-not-exist")
        provider = _provider(transport)
        candidates = samples.make_judge_candidates()
        grounding = [GroundingResult(status=GroundingStatus.NOT_FOUND) for _ in candidates]
        output = await provider.judge(candidates, b"CROP", grounding)
        assert output.result.chosen_value is None

    asyncio.run(check())
