"""Extraction behaviour: request shape, JSON parsing, usage mapping, input modes."""

import asyncio
from typing import cast

import pytest
from anthropic import AsyncAnthropic
from anthropic_doubles import FakeAnthropic, make_response

from pdf_extract_core.models.document import OcrResult, OcrWord, Page
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.testing import samples
from pdf_extract_llm_anthropic import AnthropicLlmProvider


def _provider(fake: FakeAnthropic) -> AnthropicLlmProvider:
    return AnthropicLlmProvider(
        model_name="claude-sonnet-5-5",
        prompt_version="extract-v1",
        client=cast(AsyncAnthropic, fake),
    )


def test_extract_maps_values_snippets_and_usage() -> None:
    fake = FakeAnthropic(
        responses=[
            make_response(
                '"invoice_number": "INV-42", "total": "$1,250.00", "notes": null, '
                '"_snippets": {"invoice_number": "INV-42", "total": "Total: $1,250.00"}}',
                input_tokens=1200,
                output_tokens=40,
                cache_read_input_tokens=800,
                cache_creation_input_tokens=50,
            )
        ]
    )
    result = asyncio.run(
        _provider(fake).extract(samples.make_page(), samples.make_schema(), "text")
    )

    assert result.values == {
        "invoice_number": "INV-42",
        "total": "$1,250.00",
        "notes": None,
    }
    assert result.snippets == {"invoice_number": "INV-42", "total": "Total: $1,250.00"}
    # input_tokens folds cache-creation in; cache reads land in cached_tokens.
    assert result.usage.input_tokens == 1250
    assert result.usage.output_tokens == 40
    assert result.usage.cached_tokens == 800


def test_missing_key_becomes_null_and_extra_keys_dropped() -> None:
    fake = FakeAnthropic(
        responses=[make_response('"invoice_number": "INV-9", "surprise": "ignored"}')]
    )
    result = asyncio.run(
        _provider(fake).extract(samples.make_page(), samples.make_schema(), "text")
    )

    assert result.values == {"invoice_number": "INV-9", "total": None, "notes": None}
    assert "surprise" not in result.values


def test_request_is_cacheable_tool_free_and_delimits_untrusted_text() -> None:
    fake = FakeAnthropic(
        responses=[make_response('"invoice_number": null, "total": null, "notes": null}')]
    )
    asyncio.run(_provider(fake).extract(samples.make_page(), samples.make_schema(), "text"))

    (call,) = fake.calls
    # No tools are ever offered to an extraction model.
    assert "tools" not in call
    # The stable instructions + schema block is cacheable.
    system = call["system"]
    assert system[0]["cache_control"] == {"type": "ephemeral"}
    assert "invoice_number" in system[0]["text"]
    # The untrusted page text is delimited and lives in the user turn (after the cache
    # breakpoint), and the assistant turn is prefilled with a bare "{".
    user_msg, assistant_msg = call["messages"]
    assert user_msg["role"] == "user"
    assert "<document>" in user_msg["content"]
    assert "INV-42" in user_msg["content"]
    assert assistant_msg == {"role": "assistant", "content": "{"}


def test_falls_back_to_ocr_text_when_text_layer_empty() -> None:
    page = Page(
        page_number=1,
        image_width=100,
        image_height=100,
        dpi=200,
        text_layer="   ",
        ocr=OcrResult(
            words=(
                OcrWord(
                    text="OCRONLY",
                    bbox=BoundingBox(x0=0, y0=0, x1=10, y1=10),
                    confidence=0.9,
                ),
            )
        ),
    )
    fake = FakeAnthropic(
        responses=[make_response('"invoice_number": null, "total": null, "notes": null}')]
    )
    asyncio.run(_provider(fake).extract(page, samples.make_schema(), "text"))

    (call,) = fake.calls
    assert "OCRONLY" in call["messages"][0]["content"]


def test_malformed_json_raises() -> None:
    fake = FakeAnthropic(responses=[make_response("this is not json at all")])
    with pytest.raises(ValueError, match="JSON object"):
        asyncio.run(_provider(fake).extract(samples.make_page(), samples.make_schema(), "text"))


def test_image_mode_is_rejected_without_a_call() -> None:
    fake = FakeAnthropic(responses=[make_response("{}")])
    with pytest.raises(ValueError, match="image"):
        asyncio.run(_provider(fake).extract(samples.make_page(), samples.make_schema(), "image"))
    assert fake.calls == []
