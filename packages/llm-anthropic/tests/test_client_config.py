"""Construction and configuration: API-key handling, ``from_spec``, model version."""

from typing import cast

import pytest
from anthropic import AsyncAnthropic
from anthropic_doubles import FakeAnthropic, make_response

from pdf_extract_core.models.config import ModelSpec
from pdf_extract_llm_anthropic import AnthropicLlmProvider


def test_missing_api_key_without_client_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        AnthropicLlmProvider(model_name="claude-sonnet-5-5", prompt_version="v1")


def test_api_key_read_from_env_at_construction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-key")
    provider = AnthropicLlmProvider(model_name="claude-sonnet-5-5", prompt_version="v1")
    assert provider.model_version().model_name == "claude-sonnet-5-5"


def test_explicit_api_key_overrides_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    # No env var set, but an explicit key means construction succeeds (no live call).
    provider = AnthropicLlmProvider(
        model_name="claude-sonnet-5-5", prompt_version="v1", api_key="sk-explicit"
    )
    assert provider.model_version().provider == "anthropic"


def test_empty_model_name_rejected() -> None:
    with pytest.raises(ValueError, match="model_name"):
        AnthropicLlmProvider(
            model_name="", prompt_version="v1", client=cast(AsyncAnthropic, FakeAnthropic([]))
        )


def test_from_spec_requires_anthropic_provider() -> None:
    spec = ModelSpec(provider="google", model_name="gemini-x", prompt_version="v1")
    with pytest.raises(ValueError, match="anthropic"):
        AnthropicLlmProvider.from_spec(spec, client=cast(AsyncAnthropic, FakeAnthropic([])))


def test_from_spec_builds_provider_with_role() -> None:
    spec = ModelSpec(
        provider="anthropic",
        model_name="claude-opus-5-5",
        prompt_version="judge-v1",
    )
    provider = AnthropicLlmProvider.from_spec(
        spec, role="judge", client=cast(AsyncAnthropic, FakeAnthropic([make_response("{}")]))
    )
    version = provider.model_version()
    assert version.role == "judge"
    assert version.model_name == "claude-opus-5-5"
    assert version.prompt_version == "judge-v1"
