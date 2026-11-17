"""Tests for the real-provider switch wiring (no live calls; error paths only).

These exercise that ``build_real_deps`` is importable and fails with a clear error when the
required API keys/variables are absent — never that it makes a network call.
"""

from pathlib import Path

import pytest

from pdf_extract_core.models.config import ModelConfig, ModelSpec
from pdf_extract_evals import real_providers


def _models() -> ModelConfig:
    return ModelConfig(
        llm_a=ModelSpec(
            provider="anthropic",
            model_name="claude-sonnet-5-5",
            prompt_version="v1",
            input_mode="text",
        ),
        llm_b=ModelSpec(
            provider="google",
            model_name="gemini-2.5-flash",
            prompt_version="v1",
            input_mode="image",
        ),
        judge=ModelSpec(provider="anthropic", model_name="claude-opus-5-5", prompt_version="v1"),
    )


def test_build_real_deps_requires_blob_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    # The local blob store is the first adapter constructed; with no PDF_EXTRACT_BLOB_DIR it
    # raises a clear error rather than attempting any network call.
    monkeypatch.delenv("PDF_EXTRACT_BLOB_DIR", raising=False)
    with pytest.raises((ValueError, KeyError)):
        real_providers.build_real_deps({}, models=_models())


def test_build_real_deps_requires_anthropic_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # With a blob dir and sqlite path supplied but no ANTHROPIC_API_KEY, the Claude provider
    # construction raises — again, before any request is made.
    monkeypatch.setenv("PDF_EXTRACT_BLOB_DIR", str(tmp_path))
    monkeypatch.setenv("PDF_EXTRACT_SQLITE_PATH", ":memory:")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    env = {"PDF_EXTRACT_BLOB_DIR": str(tmp_path), "PDF_EXTRACT_SQLITE_PATH": ":memory:"}
    with pytest.raises((ValueError, KeyError)):
        real_providers.build_real_deps(env, models=_models())


def test_build_real_deps_is_importable() -> None:
    assert callable(real_providers.build_real_deps)
