"""The only module that touches the google-genai SDK.

The provider talks to Gemini through the :class:`GeminiTransport` protocol, so the rest
of the package is SDK-free and unit-testable with a fake transport. :class:`SdkTransport`
is the shipped implementation; it builds an async ``genai.Client`` lazily and reads
``GEMINI_API_KEY`` **only at client construction**.
"""

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

ENV_GEMINI_API_KEY = "GEMINI_API_KEY"


@dataclass(frozen=True)
class TextPart:
    """A piece of prompt text."""

    text: str


@dataclass(frozen=True)
class ImagePart:
    """An inline image (e.g. a rendered page or a crop)."""

    data: bytes
    mime_type: str


ContentPart = TextPart | ImagePart


@dataclass(frozen=True)
class RawResponse:
    """The transport-neutral slice of a generation response the parsers need."""

    text: str | None
    usage_metadata: object


@dataclass(frozen=True)
class BatchItem:
    """One request in a batch: a stable key plus the same inputs as a generate call."""

    key: str
    system_instruction: str
    parts: Sequence[ContentPart]
    response_schema: dict[str, object]


@dataclass(frozen=True)
class BatchResult:
    """One batch response, keyed back to its :class:`BatchItem`."""

    key: str
    text: str | None
    usage_metadata: object


class GeminiTransport(Protocol):
    """Generation plus explicit context caching and batching, over the SDK or a fake."""

    async def generate(
        self,
        *,
        model: str,
        system_instruction: str,
        parts: Sequence[ContentPart],
        response_schema: dict[str, object],
        cached_content: str | None = None,
    ) -> RawResponse: ...

    async def create_cache(
        self,
        *,
        model: str,
        system_instruction: str,
        response_schema: dict[str, object],
        ttl_seconds: int = 3600,
    ) -> str:
        """Cache the stable system instruction + schema; return the cache handle name."""
        ...

    async def submit_batch(self, *, model: str, items: Sequence[BatchItem]) -> str:
        """Submit a batch of generation requests; return the batch job name."""
        ...

    async def batch_results(self, job_name: str) -> Sequence[BatchResult]:
        """Fetch a finished batch job's responses, keyed by each item's key."""
        ...


class SdkTransport:
    """``GeminiTransport`` backed by the official ``google-genai`` async client.

    The API key is read once, when the client is first constructed, from the provided
    ``api_key`` or the ``GEMINI_API_KEY`` environment variable. It is never stored on the
    instance beyond the client the SDK builds, and never logged.
    """

    def __init__(
        self,
        *,
        api_key: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self._api_key = api_key
        self._env = env
        self._client: object | None = None

    def _build_client(self) -> object:
        from google import genai

        environ: Mapping[str, str] = self._env if self._env is not None else os.environ
        key = self._api_key or environ.get(ENV_GEMINI_API_KEY)
        if not key:
            raise RuntimeError(f"missing required environment variable: {ENV_GEMINI_API_KEY}")
        return genai.Client(api_key=key)

    def _aio(self) -> object:
        if self._client is None:
            self._client = self._build_client()
        return self._client.aio  # type: ignore[attr-defined]

    @staticmethod
    def _contents(parts: Sequence[ContentPart]) -> list[object]:
        from google.genai import types

        contents: list[object] = []
        for part in parts:
            if isinstance(part, ImagePart):
                contents.append(types.Part.from_bytes(data=part.data, mime_type=part.mime_type))
            else:
                contents.append(part.text)
        return contents

    async def generate(
        self,
        *,
        model: str,
        system_instruction: str,
        parts: Sequence[ContentPart],
        response_schema: dict[str, object],
        cached_content: str | None = None,
    ) -> RawResponse:
        from google.genai import types

        # When a cache handle is supplied, the system instruction already lives in the
        # cache, so it is not resent (resending it would miss the cache).
        config = types.GenerateContentConfig(
            system_instruction=None if cached_content else system_instruction,
            response_mime_type="application/json",
            response_schema=response_schema,
            temperature=0.0,
            cached_content=cached_content,
        )
        response = await self._aio().models.generate_content(  # type: ignore[attr-defined]
            model=model, contents=self._contents(parts), config=config
        )
        return RawResponse(text=response.text, usage_metadata=response.usage_metadata)

    async def create_cache(
        self,
        *,
        model: str,
        system_instruction: str,
        response_schema: dict[str, object],
        ttl_seconds: int = 3600,
    ) -> str:
        from google.genai import types

        config = types.CreateCachedContentConfig(
            system_instruction=system_instruction,
            ttl=f"{ttl_seconds}s",
        )
        cache = await self._aio().caches.create(model=model, config=config)  # type: ignore[attr-defined]
        return str(cache.name)

    async def submit_batch(self, *, model: str, items: Sequence[BatchItem]) -> str:
        from google.genai import types

        requests = [
            {
                "contents": self._contents(item.parts),
                "config": types.GenerateContentConfig(
                    system_instruction=item.system_instruction,
                    response_mime_type="application/json",
                    response_schema=item.response_schema,
                    temperature=0.0,
                ),
            }
            for item in items
        ]
        job = await self._aio().batches.create(  # type: ignore[attr-defined]
            model=model, src={"inlined_requests": requests}
        )
        return str(job.name)

    async def batch_results(self, job_name: str) -> Sequence[BatchResult]:
        job = await self._aio().batches.get(name=job_name)  # type: ignore[attr-defined]
        results: list[BatchResult] = []
        inlined = getattr(getattr(job, "dest", None), "inlined_responses", None) or []
        for index, entry in enumerate(inlined):
            response = getattr(entry, "response", None)
            results.append(
                BatchResult(
                    key=str(index),
                    text=getattr(response, "text", None),
                    usage_metadata=getattr(response, "usage_metadata", None),
                )
            )
        return results
