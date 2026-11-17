"""Tests for the Gemini embedding adapter, using a deterministic injected fake.

No live network call and no API key: the embed function is injected. These cover the
Protocol conformance, dimension validation, the query helper and the env config loader.
"""

import asyncio
from collections.abc import Sequence

import pytest

from pdf_extract_embeddings_gemini import (
    EmbeddingConfig,
    EmbeddingProvider,
    EmbeddingResult,
    GeminiEmbeddingProvider,
    load_embedding_config,
)
from pdf_extract_embeddings_gemini.env import (
    ENV_EMBEDDING_DIM,
    ENV_EMBEDDING_MODEL,
    ENV_EMBEDDING_PROVIDER,
)
from pdf_extract_embeddings_gemini.gemini import EmbedFn

DIM = 8


def _fake_embed(dim: int = DIM) -> EmbedFn:
    async def embed(model: str, texts: Sequence[str], d: int) -> list[tuple[float, ...]]:
        # Deterministic pseudo-vector per text; length is this fake's own `dim` so a
        # mismatch with the provider's configured dim can be exercised.
        return [tuple(float((len(t) + i) % 5) for i in range(dim)) for t in texts]

    return embed


def _provider(dim: int = DIM) -> GeminiEmbeddingProvider:
    config = EmbeddingConfig(provider="gemini", model_name="text-embedding-004", dim=dim)
    return GeminiEmbeddingProvider(config, embed_fn=_fake_embed(dim))


def test_is_embedding_provider() -> None:
    assert isinstance(_provider(), EmbeddingProvider)


def test_embedding_version() -> None:
    version = _provider().embedding_version()
    assert version.provider == "gemini"
    assert version.model_name == "text-embedding-004"
    assert version.version
    assert version.dim == DIM


def test_embed_one_vector_per_text() -> None:
    async def check() -> None:
        result = await _provider().embed(["alpha", "beta", "gamma"])
        assert isinstance(result, EmbeddingResult)
        assert len(result.vectors) == 3
        for vector in result.vectors:
            assert len(vector) == DIM
        assert result.version.dim == DIM

    asyncio.run(check())


def test_embed_empty_is_empty() -> None:
    async def check() -> None:
        result = await _provider().embed([])
        assert result.vectors == ()

    asyncio.run(check())


def test_embed_query_returns_single_vector() -> None:
    async def check() -> None:
        vector = await _provider().embed_query("how much did acme invoice?")
        assert len(vector) == DIM
        assert all(isinstance(v, float) for v in vector)

    asyncio.run(check())


def test_wrong_dimension_is_rejected() -> None:
    async def check() -> None:
        # Backend yields dim=4 vectors but the provider is configured for dim=8.
        provider = GeminiEmbeddingProvider(
            EmbeddingConfig(provider="gemini", model_name="m", dim=8),
            embed_fn=_fake_embed(4),
        )
        with pytest.raises(ValueError, match="dimension"):
            await provider.embed(["x"])

    asyncio.run(check())


def test_wrong_count_is_rejected() -> None:
    async def check() -> None:
        async def drops_one(model: str, texts: Sequence[str], d: int) -> list[tuple[float, ...]]:
            return [tuple(0.0 for _ in range(d))]  # one vector regardless of input count

        provider = GeminiEmbeddingProvider(
            EmbeddingConfig(provider="gemini", model_name="m", dim=DIM),
            embed_fn=drops_one,
        )
        with pytest.raises(ValueError, match="vectors"):
            await provider.embed(["a", "b"])

    asyncio.run(check())


def test_requires_key_without_embed_fn() -> None:
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiEmbeddingProvider(
            EmbeddingConfig(provider="gemini", model_name="m", dim=DIM),
            api_key=None,
            embed_fn=None,
        )


def test_load_embedding_config_from_env() -> None:
    env = {
        ENV_EMBEDDING_PROVIDER: "gemini",
        ENV_EMBEDDING_MODEL: "text-embedding-004",
        ENV_EMBEDDING_DIM: "768",
    }
    config = load_embedding_config(env)
    assert config.provider == "gemini"
    assert config.model_name == "text-embedding-004"
    assert config.dim == 768


def test_load_embedding_config_missing_var() -> None:
    with pytest.raises(KeyError, match=ENV_EMBEDDING_DIM):
        load_embedding_config({ENV_EMBEDDING_PROVIDER: "gemini", ENV_EMBEDDING_MODEL: "m"})


def test_load_embedding_config_non_integer_dim() -> None:
    env = {
        ENV_EMBEDDING_PROVIDER: "gemini",
        ENV_EMBEDDING_MODEL: "m",
        ENV_EMBEDDING_DIM: "not-a-number",
    }
    with pytest.raises(ValueError, match="integer"):
        load_embedding_config(env)
