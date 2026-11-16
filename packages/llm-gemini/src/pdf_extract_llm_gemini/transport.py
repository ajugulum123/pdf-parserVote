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


class GeminiTransport(Protocol):
    """One structured-JSON generation call. Implemented by the SDK or a test fake."""

    async def generate(
        self,
        *,
        model: str,
        system_instruction: str,
        parts: Sequence[ContentPart],
        response_schema: dict[str, object],
    ) -> RawResponse: ...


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

    def _aio_models(self) -> object:
        if self._client is None:
            self._client = self._build_client()
        # ``client.aio.models`` is the async generation surface.
        return self._client.aio.models  # type: ignore[attr-defined]

    async def generate(
        self,
        *,
        model: str,
        system_instruction: str,
        parts: Sequence[ContentPart],
        response_schema: dict[str, object],
    ) -> RawResponse:
        from google.genai import types

        contents: list[object] = []
        for part in parts:
            if isinstance(part, ImagePart):
                contents.append(types.Part.from_bytes(data=part.data, mime_type=part.mime_type))
            else:
                contents.append(part.text)
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=response_schema,
            temperature=0.0,
        )
        response = await self._aio_models().generate_content(  # type: ignore[attr-defined]
            model=model, contents=contents, config=config
        )
        return RawResponse(text=response.text, usage_metadata=response.usage_metadata)
