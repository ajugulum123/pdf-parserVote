import pytest
from pydantic import ValidationError

from pdf_extract_core.models.config import ModelRole, ModelSpec
from pdf_extract_core.testing import samples


def test_model_config_separate_judge_role() -> None:
    config = samples.make_model_config()
    assert config.spec(ModelRole.LLM_A).input_mode == "text"
    assert config.spec(ModelRole.LLM_B).input_mode == "image"
    # The judge is configured independently of the two voters.
    assert config.spec(ModelRole.JUDGE).model_name == "claude-opus-5-5"
    assert config.spec(ModelRole.JUDGE).input_mode is None
    assert config.spec(ModelRole.JUDGE) is config.judge


def test_model_spec_requires_fields() -> None:
    with pytest.raises(ValidationError):
        ModelSpec(provider="", model_name="m", prompt_version="v")


def test_model_role_values() -> None:
    assert {r.value for r in ModelRole} == {"llm_a", "llm_b", "judge"}


def test_voter_and_judge_can_share_provider_different_model() -> None:
    config = samples.make_model_config()
    assert config.llm_a.provider == config.judge.provider == "anthropic"
    assert config.llm_a.model_name != config.judge.model_name
