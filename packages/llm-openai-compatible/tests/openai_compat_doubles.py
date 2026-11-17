"""Test doubles for the OpenAI-compatible adapter — no live HTTP is ever made.

A :func:`routing_transport` answers ``/chat/completions`` with an extract- or judge-shaped
JSON reply chosen from the request's system message, recording every request body so tests
can assert on the sent shape. :func:`make_provider` wires one to a real adapter over an
``httpx.AsyncClient`` mock transport. :class:`StubBlobStore` serves page-image bytes for
image-mode extraction without touching any real storage.
"""

import json
from collections.abc import Callable
from typing import Any

import httpx

from pdf_extract_llm_openai_compatible import OpenAICompatibleLlmProvider

BASE_URL = "http://localhost:8000/v1"


class StubBlobStore:
    """Minimal in-memory :class:`BlobStore` serving fixed bytes for any key."""

    def __init__(self, data: bytes = b"fake-png-bytes") -> None:
        self._data = data
        self.gets: list[str] = []

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        return key

    async def get(self, key: str) -> bytes:
        self.gets.append(key)
        return self._data

    async def exists(self, key: str) -> bool:
        return True


def completion_response(content: str, *, usage: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build an OpenAI-compatible chat-completions response whose reply body is ``content``."""
    body: dict[str, Any] = {
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
    }
    if usage is not None:
        body["usage"] = usage
    return body


def routing_transport(
    calls: list[dict[str, Any]],
    *,
    extract_content: str = '{"invoice_number": "INV-42", "total": "$1,250.00", "notes": null}',
    judge_content: str = '{"candidate_id": null, "snippet": null, "reason": "none"}',
    usage: dict[str, Any] | None = None,
) -> httpx.MockTransport:
    """A transport that records request bodies and routes by the system message."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        body = json.loads(request.content)
        calls.append({"body": body, "headers": dict(request.headers)})
        system = body["messages"][0]["content"]
        content = judge_content if "adjudicate" in system else extract_content
        return httpx.Response(200, json=completion_response(content, usage=usage))

    return httpx.MockTransport(handler)


def fixed_transport(
    content: str, *, status: int = 200, usage: dict[str, Any] | None = None
) -> httpx.MockTransport:
    """A transport that always returns ``content`` (or an error ``status``)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if status != 200:
            return httpx.Response(status, json={"error": "boom"})
        return httpx.Response(200, json=completion_response(content, usage=usage))

    return httpx.MockTransport(handler)


def make_provider(
    transport: httpx.MockTransport,
    *,
    api_key: str | None = None,
    blob_store: StubBlobStore | None = None,
    role: str = "llm_a",
) -> OpenAICompatibleLlmProvider:
    """Build an adapter backed by ``transport`` and an optional stub blob store."""
    from pdf_extract_llm_openai_compatible import EndpointConfig

    client = httpx.AsyncClient(transport=transport, base_url=BASE_URL)
    return OpenAICompatibleLlmProvider(
        model_name="llama-3.3-70b-instruct",
        prompt_version="extract-v1",
        role=role,
        config=EndpointConfig(base_url=BASE_URL, api_key=api_key),
        client=client,
        blob_store=blob_store,
    )


def make_routing_provider(
    *,
    api_key: str | None = None,
    blob_store: StubBlobStore | None = None,
) -> tuple[OpenAICompatibleLlmProvider, list[dict[str, Any]]]:
    """A provider over a routing transport, plus the list its requests are recorded into."""
    calls: list[dict[str, Any]] = []
    provider = make_provider(routing_transport(calls), api_key=api_key, blob_store=blob_store)
    return provider, calls


# A reusable Callable alias for handlers, for tests that build their own transport.
Handler = Callable[[httpx.Request], httpx.Response]
