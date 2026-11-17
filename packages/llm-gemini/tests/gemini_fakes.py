"""Shared test doubles for the Gemini adapter (no live calls, no SDK).

``FakeTransport`` reads the ``response_schema`` the provider sends and returns a canned
JSON response shaped to it, so one fake serves both extract and judge calls. It records
every call for assertions. ``FakeUsage`` mimics the SDK's ``usage_metadata`` object.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from pdf_extract_llm_gemini.transport import (
    BatchItem,
    BatchResult,
    ContentPart,
    ImagePart,
    RawResponse,
    TextPart,
)


@dataclass
class PreloadedBlobStore:
    """A ``BlobStore`` backed by a dict given at construction (sync-preloadable)."""

    images: dict[str, bytes] = field(default_factory=dict)

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        self.images[key] = data
        return key

    async def get(self, key: str) -> bytes:
        return self.images[key]

    async def exists(self, key: str) -> bool:
        return key in self.images


@dataclass(frozen=True)
class FakeUsage:
    """Stand-in for the SDK's ``usage_metadata`` (duck-typed by the parser)."""

    prompt_token_count: int = 1200
    candidates_token_count: int = 60
    cached_content_token_count: int = 10


@dataclass
class RecordedCall:
    """One ``generate`` invocation captured by :class:`FakeTransport`."""

    model: str
    system_instruction: str
    parts: Sequence[ContentPart]
    response_schema: dict[str, object]
    cached_content: str | None = None


@dataclass
class CreatedCache:
    """One ``create_cache`` invocation captured by :class:`FakeTransport`."""

    model: str
    system_instruction: str
    response_schema: dict[str, object]
    ttl_seconds: int
    name: str


@dataclass
class FakeTransport:
    """A ``GeminiTransport`` that fabricates a schema-shaped JSON response.

    For an extraction schema it fills every field with ``extract_value`` and a snippet;
    for a judge schema it picks the first allowed candidate id (or echoes ``judge_id``).
    """

    extract_value: str | None = "VALUE"
    judge_id: str | None = None
    usage: FakeUsage = field(default_factory=FakeUsage)
    calls: list[RecordedCall] = field(default_factory=list)
    caches: list[CreatedCache] = field(default_factory=list)
    batches: list[Sequence[BatchItem]] = field(default_factory=list)

    async def generate(
        self,
        *,
        model: str,
        system_instruction: str,
        parts: Sequence[ContentPart],
        response_schema: dict[str, object],
        cached_content: str | None = None,
    ) -> RawResponse:
        self.calls.append(
            RecordedCall(model, system_instruction, list(parts), response_schema, cached_content)
        )
        return RawResponse(text=self._payload(response_schema), usage_metadata=self.usage)

    async def create_cache(
        self,
        *,
        model: str,
        system_instruction: str,
        response_schema: dict[str, object],
        ttl_seconds: int = 3600,
    ) -> str:
        name = f"cachedContents/fake-{len(self.caches)}"
        self.caches.append(
            CreatedCache(model, system_instruction, response_schema, ttl_seconds, name)
        )
        return name

    async def submit_batch(self, *, model: str, items: Sequence[BatchItem]) -> str:
        self.batches.append(list(items))
        return f"batches/fake-{len(self.batches) - 1}"

    async def batch_results(self, job_name: str) -> Sequence[BatchResult]:
        index = int(job_name.rsplit("-", 1)[-1])
        return [
            BatchResult(
                key=item.key, text=self._payload(item.response_schema), usage_metadata=self.usage
            )
            for item in self.batches[index]
        ]

    def _payload(self, response_schema: dict[str, object]) -> str:
        properties = _properties(response_schema)
        if "chosen_id" in properties:
            payload = self._judge_payload(properties)
        else:
            payload = {
                name: {"value": self.extract_value, "snippet": f"snippet-{name}"}
                for name in properties
            }
        return json.dumps(payload)

    def _judge_payload(self, properties: dict[str, Any]) -> dict[str, object]:
        chosen = self.judge_id
        if chosen is None:
            enum = properties.get("chosen_id", {}).get("enum")
            chosen = enum[0] if isinstance(enum, list) and enum else None
        return {"chosen_id": chosen, "snippet": "crop-snippet", "reason": "best supported"}

    @property
    def last(self) -> RecordedCall:
        return self.calls[-1]


def _properties(response_schema: dict[str, object]) -> dict[str, Any]:
    props = response_schema.get("properties")
    return props if isinstance(props, dict) else {}


def text_of(parts: Sequence[ContentPart]) -> str:
    """Concatenate the text of all :class:`TextPart`s in ``parts``."""
    return "\n".join(p.text for p in parts if isinstance(p, TextPart))


def has_image(parts: Sequence[ContentPart]) -> bool:
    return any(isinstance(p, ImagePart) for p in parts)
