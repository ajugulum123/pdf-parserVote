"""Config loading, env names, from_spec and auth-header behavior."""

import asyncio

import pytest
from openai_compat_doubles import fixed_transport, make_provider

from pdf_extract_core.models.config import ModelSpec
from pdf_extract_llm_openai_compatible import (
    ENV_API_KEY,
    ENV_BASE_URL,
    EndpointConfig,
    OpenAICompatibleLlmProvider,
    load_endpoint_config,
)


def test_load_endpoint_config_reads_names() -> None:
    env = {ENV_BASE_URL: "http://host:8000/v1", ENV_API_KEY: "sk-local"}
    config = load_endpoint_config(env)
    assert config.base_url == "http://host:8000/v1"
    assert config.api_key == "sk-local"


def test_load_endpoint_config_api_key_optional() -> None:
    config = load_endpoint_config({ENV_BASE_URL: "http://host:8000/v1"})
    assert config.api_key is None
    # An empty string is normalized to None (no Authorization header will be sent).
    config2 = load_endpoint_config({ENV_BASE_URL: "http://host:8000/v1", ENV_API_KEY: ""})
    assert config2.api_key is None


def test_load_endpoint_config_requires_base_url() -> None:
    with pytest.raises(KeyError, match=ENV_BASE_URL):
        load_endpoint_config({})


def test_api_key_is_not_in_repr() -> None:
    config = EndpointConfig(base_url="http://h/v1", api_key="secret-value")
    assert "secret-value" not in repr(config)


def test_from_spec_requires_matching_provider() -> None:
    spec = ModelSpec(provider="anthropic", model_name="m", prompt_version="v1")
    with pytest.raises(ValueError, match="openai_compatible"):
        OpenAICompatibleLlmProvider.from_spec(spec)


def test_from_spec_builds_provider() -> None:
    import httpx

    spec = ModelSpec(
        provider="openai_compatible", model_name="qwen2.5", prompt_version="v2", input_mode="text"
    )
    client = httpx.AsyncClient(transport=fixed_transport("{}"), base_url="http://h/v1")
    provider = OpenAICompatibleLlmProvider.from_spec(
        spec, config=EndpointConfig(base_url="http://h/v1"), client=client
    )
    version = provider.model_version()
    assert version.provider == "openai_compatible"
    assert version.model_name == "qwen2.5"
    assert version.prompt_version == "v2"


def test_requires_model_and_prompt_version() -> None:
    with pytest.raises(ValueError, match="model_name"):
        OpenAICompatibleLlmProvider(
            model_name="", prompt_version="v1", config=EndpointConfig(base_url="http://h/v1")
        )
    with pytest.raises(ValueError, match="prompt_version"):
        OpenAICompatibleLlmProvider(
            model_name="m", prompt_version="", config=EndpointConfig(base_url="http://h/v1")
        )


def test_bearer_header_sent_only_when_key_present() -> None:
    from pdf_extract_core.testing import samples

    async def check() -> None:
        with_key = make_provider(
            fixed_transport('{"invoice_number": null, "total": null, "notes": null}'),
            api_key="sk-abc",
        )
        no_key = make_provider(
            fixed_transport('{"invoice_number": null, "total": null, "notes": null}')
        )
        # Reach into the private header builder: a Bearer header iff a key is configured.
        assert with_key._headers()["Authorization"] == "Bearer sk-abc"
        assert "Authorization" not in no_key._headers()
        # And a real call still succeeds in both cases.
        await with_key.extract(samples.make_page(), samples.make_schema(), "text")
        await no_key.extract(samples.make_page(), samples.make_schema(), "text")

    asyncio.run(check())
