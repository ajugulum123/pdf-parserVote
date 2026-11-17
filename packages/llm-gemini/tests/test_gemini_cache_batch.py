"""Gemini context caching and batch extraction (no SDK, no live calls)."""

import asyncio
from typing import Any, cast

from gemini_fakes import FakeTransport, PreloadedBlobStore

from pdf_extract_core.models.config import ModelSpec
from pdf_extract_core.testing import samples
from pdf_extract_llm_gemini import GeminiBatchExtractor, GeminiLlmProvider, prompts

_SPEC = ModelSpec(
    provider="google", model_name="gemini-test", prompt_version="extract-v1", input_mode="image"
)


def test_create_extract_cache_caches_the_system_instruction_and_schema() -> None:
    async def check() -> None:
        transport = FakeTransport()
        provider = GeminiLlmProvider(_SPEC, transport=transport)
        schema = samples.make_schema()

        name = await provider.create_extract_cache(schema, ttl_seconds=1800)

        assert name == "cachedContents/fake-0"
        (cache,) = transport.caches
        assert cache.system_instruction == prompts.EXTRACT_SYSTEM_INSTRUCTION
        assert cache.ttl_seconds == 1800
        props = cast(dict[str, Any], cache.response_schema["properties"])
        assert set(props) == set(schema.field_names)

    asyncio.run(check())


def test_cached_handle_is_sent_on_subsequent_extracts() -> None:
    async def check() -> None:
        transport = FakeTransport()
        provider = GeminiLlmProvider(_SPEC, transport=transport)
        schema = samples.make_schema()
        await provider.create_extract_cache(schema)

        await provider.extract(samples.make_page(), schema, "text")

        assert transport.last.cached_content == "cachedContents/fake-0"

    asyncio.run(check())


def test_cached_content_constructor_arg_is_used() -> None:
    async def check() -> None:
        transport = FakeTransport()
        provider = GeminiLlmProvider(_SPEC, transport=transport, cached_content="cachedContents/x")
        await provider.extract(samples.make_page(), samples.make_schema(), "text")
        assert transport.last.cached_content == "cachedContents/x"

    asyncio.run(check())


def test_batch_build_submit_and_parse_roundtrip() -> None:
    async def check() -> None:
        transport = FakeTransport(extract_value="BATCHED")
        blob = PreloadedBlobStore(images={"docs/sample/page-1.png": b"png"})
        extractor = GeminiBatchExtractor(_SPEC, transport=transport, blob_store=blob)
        schema = samples.make_schema()

        item1 = await extractor.build_item("doc1", samples.make_page(), schema, "image")
        item2 = await extractor.build_item("doc2", samples.make_page(), schema, "text")
        assert item1.system_instruction == prompts.EXTRACT_SYSTEM_INSTRUCTION

        job = await extractor.submit([item1, item2])
        assert job.startswith("batches/")
        assert [i.key for i in transport.batches[0]] == ["doc1", "doc2"]

        results = await extractor.results(job, {"doc1": schema, "doc2": schema})
        assert set(results) == {"doc1", "doc2"}
        for extraction in results.values():
            assert set(extraction.values) == set(schema.field_names)
            assert all(v == "BATCHED" for v in extraction.values.values())
            assert extraction.usage.input_tokens == transport.usage.prompt_token_count

    asyncio.run(check())
