"""Batch extraction: request shape (cacheable, tool-free), submit, and result parsing."""

import asyncio
from typing import Any, cast

from anthropic import AsyncAnthropic
from anthropic_doubles import FakeAnthropicBatch, make_individual_response

from pdf_extract_core.testing import samples
from pdf_extract_llm_anthropic import AnthropicBatchSubmitter


def _submitter(fake: FakeAnthropicBatch) -> AnthropicBatchSubmitter:
    return AnthropicBatchSubmitter(
        model_name="claude-sonnet-5-5",
        prompt_version="extract-v1",
        client=cast(AsyncAnthropic, fake),
    )


def test_extract_request_carries_the_cacheable_tool_free_body() -> None:
    sub = _submitter(FakeAnthropicBatch())
    request = sub.extract_request("p1", samples.make_page(), samples.make_schema())

    assert request["custom_id"] == "p1"
    params = request["params"]
    assert params["model"] == "claude-sonnet-5-5"
    assert "tools" not in params
    # The stable instructions+schema block carries the cache breakpoint.
    system = cast(list[dict[str, Any]], params["system"])
    assert system[0]["cache_control"] == {"type": "ephemeral"}
    messages = cast(list[dict[str, Any]], params["messages"])
    user_msg, assistant_msg = messages
    assert "<document>" in user_msg["content"]
    assert assistant_msg == {"role": "assistant", "content": "{"}


def test_submit_sends_all_requests_and_returns_a_batch_id() -> None:
    fake = FakeAnthropicBatch()
    sub = _submitter(fake)
    requests = [
        sub.extract_request("p1", samples.make_page(), samples.make_schema()),
        sub.extract_request("p2", samples.make_page(), samples.make_schema()),
    ]
    batch_id = asyncio.run(sub.submit(requests))

    assert batch_id == "batch_fake"
    assert len(fake.created) == 1
    assert [r["custom_id"] for r in fake.created[0]] == ["p1", "p2"]


def test_results_parse_succeeded_and_surface_errors() -> None:
    fake = FakeAnthropicBatch(
        results=[
            make_individual_response(
                "p1",
                '"invoice_number": "INV-42", "total": "$1,250.00", "notes": null, '
                '"_snippets": {"invoice_number": "INV-42"}}',
                input_tokens=1200,
                output_tokens=40,
            ),
            make_individual_response("p2", error_type="expired"),
        ]
    )
    sub = _submitter(fake)
    schema = samples.make_schema()

    results = asyncio.run(sub.results("batch_fake", {"p1": schema, "p2": schema}))

    assert set(results.extractions) == {"p1"}
    p1 = results.extractions["p1"]
    assert p1.values == {"invoice_number": "INV-42", "total": "$1,250.00", "notes": None}
    assert p1.snippets == {"invoice_number": "INV-42"}
    assert p1.usage.input_tokens == 1200
    assert p1.usage.output_tokens == 40
    assert results.errors == {"p2": "expired"}


def test_status_reports_processing_state() -> None:
    sub = _submitter(FakeAnthropicBatch())
    assert asyncio.run(sub.status("batch_fake")) == "ended"
