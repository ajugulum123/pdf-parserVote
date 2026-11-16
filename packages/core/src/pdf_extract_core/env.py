"""Environment-variable names the core reads, and the model-config loader.

Only the LLM role configuration touches the environment in the core, so only those
names live here. Adapter packages read their own names (``TESSERACT_CMD``,
``PDF_EXTRACT_BLOB_DIR``, ``PDF_EXTRACT_SQLITE_PATH``, ``ANTHROPIC_API_KEY``,
``GEMINI_API_KEY``); the repo-root ``.env.example`` documents every name. This module
reads provider and model *names* from the environment — never secrets.
"""

import os
from collections.abc import Mapping

from pdf_extract_core.models.config import ModelConfig, ModelSpec

ENV_LLM_A_PROVIDER = "PDF_EXTRACT_LLM_A_PROVIDER"
ENV_LLM_A_MODEL = "PDF_EXTRACT_LLM_A_MODEL"
ENV_LLM_B_PROVIDER = "PDF_EXTRACT_LLM_B_PROVIDER"
ENV_LLM_B_MODEL = "PDF_EXTRACT_LLM_B_MODEL"
ENV_JUDGE_PROVIDER = "PDF_EXTRACT_JUDGE_PROVIDER"
ENV_JUDGE_MODEL = "PDF_EXTRACT_JUDGE_MODEL"


def _require(env: Mapping[str, str], name: str) -> str:
    value = env.get(name)
    if not value:
        raise KeyError(f"missing required environment variable: {name}")
    return value


def load_model_config(
    env: Mapping[str, str] | None = None,
    *,
    llm_a_prompt_version: str = "v1",
    llm_b_prompt_version: str = "v1",
    judge_prompt_version: str = "v1",
) -> ModelConfig:
    """Build a :class:`ModelConfig` from the environment.

    Providers and model names come from the environment (by the names above); prompt
    versions come from the caller, since they are code/config, not environment. The
    voters are decorrelated by input mode (``llm_a`` text, ``llm_b`` image); the judge
    is configured independently.
    """
    environ: Mapping[str, str] = env if env is not None else os.environ
    return ModelConfig(
        llm_a=ModelSpec(
            provider=_require(environ, ENV_LLM_A_PROVIDER),
            model_name=_require(environ, ENV_LLM_A_MODEL),
            prompt_version=llm_a_prompt_version,
            input_mode="text",
        ),
        llm_b=ModelSpec(
            provider=_require(environ, ENV_LLM_B_PROVIDER),
            model_name=_require(environ, ENV_LLM_B_MODEL),
            prompt_version=llm_b_prompt_version,
            input_mode="image",
        ),
        judge=ModelSpec(
            provider=_require(environ, ENV_JUDGE_PROVIDER),
            model_name=_require(environ, ENV_JUDGE_MODEL),
            prompt_version=judge_prompt_version,
        ),
    )
