"""Environment-variable names and config loader for the Gemini embedding adapter.

The adapter reads provider/model *names* and the vector dimension from the environment,
and the API key as a secret. All names are fixed by the repo-root ``.env.example``; no
value is ever hardcoded or logged.
"""

import os
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

ENV_API_KEY = "GEMINI_API_KEY"
ENV_EMBEDDING_PROVIDER = "PDF_EXTRACT_EMBEDDING_PROVIDER"
ENV_EMBEDDING_MODEL = "PDF_EXTRACT_EMBEDDING_MODEL"
ENV_EMBEDDING_DIM = "PDF_EXTRACT_EMBEDDING_DIM"


class EmbeddingConfig(BaseModel):
    """Non-secret embedding configuration read from the environment."""

    model_config = ConfigDict(frozen=True)

    provider: str = Field(min_length=1)
    model_name: str = Field(min_length=1)
    dim: int = Field(gt=0)


def load_embedding_config(env: Mapping[str, str] | None = None) -> EmbeddingConfig:
    """Build an :class:`EmbeddingConfig` from the environment (names, never secrets)."""
    environ: Mapping[str, str] = env if env is not None else os.environ
    provider = environ.get(ENV_EMBEDDING_PROVIDER)
    model_name = environ.get(ENV_EMBEDDING_MODEL)
    dim_raw = environ.get(ENV_EMBEDDING_DIM)
    if not provider:
        raise KeyError(f"missing required environment variable: {ENV_EMBEDDING_PROVIDER}")
    if not model_name:
        raise KeyError(f"missing required environment variable: {ENV_EMBEDDING_MODEL}")
    if not dim_raw:
        raise KeyError(f"missing required environment variable: {ENV_EMBEDDING_DIM}")
    try:
        dim = int(dim_raw)
    except ValueError as exc:
        raise ValueError(f"{ENV_EMBEDDING_DIM} must be an integer, got {dim_raw!r}") from exc
    return EmbeddingConfig(provider=provider, model_name=model_name, dim=dim)
