import pytest

from pdf_extract_core.env import load_model_config

# A fake environment mapping; never real values or a real .env file.
_ENV = {
    "PDF_EXTRACT_LLM_A_PROVIDER": "anthropic",
    "PDF_EXTRACT_LLM_A_MODEL": "claude-sonnet-5-5",
    "PDF_EXTRACT_LLM_B_PROVIDER": "google",
    "PDF_EXTRACT_LLM_B_MODEL": "gemini-2.5",
    "PDF_EXTRACT_JUDGE_PROVIDER": "anthropic",
    "PDF_EXTRACT_JUDGE_MODEL": "claude-opus-5-5",
}


def test_load_model_config_from_env() -> None:
    config = load_model_config(_ENV, judge_prompt_version="judge-v2")
    assert config.llm_a.provider == "anthropic"
    assert config.llm_a.model_name == "claude-sonnet-5-5"
    assert config.llm_a.input_mode == "text"
    assert config.llm_b.provider == "google"
    assert config.llm_b.input_mode == "image"
    assert config.judge.model_name == "claude-opus-5-5"
    assert config.judge.prompt_version == "judge-v2"
    assert config.judge.input_mode is None


def test_missing_variable_raises() -> None:
    partial = dict(_ENV)
    del partial["PDF_EXTRACT_JUDGE_MODEL"]
    with pytest.raises(KeyError):
        load_model_config(partial)


def test_empty_variable_raises() -> None:
    partial = dict(_ENV)
    partial["PDF_EXTRACT_LLM_A_PROVIDER"] = ""
    with pytest.raises(KeyError):
        load_model_config(partial)
