"""Environment-variable names and config loader for the OpenAI-compatible adapter.

Fixed names from the repo-root ``.env.example``. The base URL points at an
OpenAI-compatible ``/v1`` endpoint (a self-hosted vLLM/Ollama server, or any hosted
service that speaks the same API). The API key is a *secret*: it is read from the
environment, never hardcoded, stored on a model, or logged, and is optional — many
self-hosted endpoints need no key, in which case no ``Authorization`` header is sent.
Model names come from the core :class:`ModelSpec`, not from here.
"""

import os
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field

ENV_BASE_URL = "PDF_EXTRACT_OPENAI_COMPAT_BASE_URL"
ENV_API_KEY = "PDF_EXTRACT_OPENAI_COMPAT_API_KEY"

_PROVIDER = "openai_compatible"


class EndpointConfig(BaseModel):
    """Connection config for an OpenAI-compatible endpoint.

    ``base_url`` is the server root up to and including ``/v1`` (e.g.
    ``http://localhost:8000/v1``); the adapter posts to ``<base_url>/chat/completions``.
    ``api_key`` is a secret held only for the request header and is optional.
    """

    model_config = ConfigDict(frozen=True)

    base_url: str = Field(min_length=1)
    api_key: str | None = Field(default=None, repr=False)


def load_endpoint_config(env: Mapping[str, str] | None = None) -> EndpointConfig:
    """Build an :class:`EndpointConfig` from the environment.

    The base URL is required; the API key is optional (``None`` when unset or empty).
    """
    environ: Mapping[str, str] = env if env is not None else os.environ
    base_url = environ.get(ENV_BASE_URL)
    if not base_url:
        raise KeyError(f"missing required environment variable: {ENV_BASE_URL}")
    api_key = environ.get(ENV_API_KEY) or None
    return EndpointConfig(base_url=base_url, api_key=api_key)
