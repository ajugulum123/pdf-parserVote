"""Gemini-backed :class:`~pdf_extract_embeddings_gemini.interface.EmbeddingProvider`.

Turns text into fixed-dimension vectors using Google's Gemini embedding models. The
vendor SDK (``google-genai``) is a **lazy, optional** dependency: it is imported only
inside the default client factory, so this module type-checks and tests run without it
installed and without a network call. The embed function is injectable, which is how
tests exercise the adapter with a deterministic fake — no live call, no API key.

Reads its configuration from the environment by the fixed names in
:mod:`pdf_extract_embeddings_gemini.env`; the API key is read as a secret and never
stored on the instance or logged.
"""

import importlib
import os
from collections.abc import Awaitable, Callable, Sequence

from pdf_extract_embeddings_gemini.env import (
    ENV_API_KEY,
    EmbeddingConfig,
    load_embedding_config,
)
from pdf_extract_embeddings_gemini.interface import EmbeddingResult, EmbeddingVersion

# (model_name, texts, dim) -> one vector per text. Async because embedding is network I/O.
EmbedFn = Callable[[str, Sequence[str], int], Awaitable[Sequence[Sequence[float]]]]

PROVIDER_NAME = "gemini"


def _default_embed_fn(api_key: str) -> EmbedFn:
    """Build an embed function backed by the google-genai async client (lazy import)."""

    async def embed(model: str, texts: Sequence[str], dim: int) -> Sequence[Sequence[float]]:
        genai = importlib.import_module("google.genai")
        types = importlib.import_module("google.genai.types")
        client = genai.Client(api_key=api_key)
        response = await client.aio.models.embed_content(
            model=model,
            contents=list(texts),
            config=types.EmbedContentConfig(output_dimensionality=dim),
        )
        return [tuple(embedding.values) for embedding in response.embeddings]

    return embed


class GeminiEmbeddingProvider:
    """Embeds text with a Gemini model; vectors are validated to the configured ``dim``."""

    def __init__(
        self,
        config: EmbeddingConfig | None = None,
        *,
        version: str = "gemini-embed-v1",
        embed_fn: EmbedFn | None = None,
        api_key: str | None = None,
    ) -> None:
        self._config = config if config is not None else load_embedding_config()
        self._version = version
        if embed_fn is not None:
            self._embed_fn = embed_fn
        else:
            key = api_key if api_key is not None else os.environ.get(ENV_API_KEY)
            if not key:
                raise ValueError(
                    f"no Gemini API key: pass embed_fn=, api_key=, or set {ENV_API_KEY}"
                )
            self._embed_fn = _default_embed_fn(key)

    def embedding_version(self) -> EmbeddingVersion:
        return EmbeddingVersion(
            provider=PROVIDER_NAME,
            model_name=self._config.model_name,
            version=self._version,
            dim=self._config.dim,
        )

    async def embed(self, texts: Sequence[str]) -> EmbeddingResult:
        """Embed each text; raises if the backend returns the wrong count or dimension."""
        materialized = list(texts)
        raw = await self._embed_fn(self._config.model_name, materialized, self._config.dim)
        vectors = tuple(tuple(float(v) for v in vector) for vector in raw)
        if len(vectors) != len(materialized):
            raise ValueError(
                f"embedding backend returned {len(vectors)} vectors for {len(materialized)} texts"
            )
        for vector in vectors:
            if len(vector) != self._config.dim:
                raise ValueError(
                    f"embedding has dimension {len(vector)}, expected {self._config.dim}"
                )
        return EmbeddingResult(vectors=vectors, version=self.embedding_version())

    async def embed_query(self, text: str) -> tuple[float, ...]:
        """Embed a single query string and return its vector."""
        result = await self.embed([text])
        return result.vectors[0]
