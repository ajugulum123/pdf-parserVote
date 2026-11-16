"""Unit tests for the pure prompt and response-schema builders."""

from pdf_extract_core.adapters.llm import JudgeCandidate
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus
from pdf_extract_core.testing import samples
from pdf_extract_llm_gemini import prompts


def test_extract_schema_requires_every_field() -> None:
    schema = samples.make_schema()
    built = prompts.build_extract_schema(schema)
    assert built["type"] == "object"
    required = built["required"]
    assert isinstance(required, list)
    assert set(required) == set(schema.field_names)
    properties = built["properties"]
    assert isinstance(properties, dict)
    for name in schema.field_names:
        field = properties[name]
        assert field["properties"]["value"]["nullable"] is True
        assert field["required"] == ["value", "snippet"]


def test_judge_schema_constrains_chosen_id_to_candidate_ids() -> None:
    candidates = samples.make_judge_candidates()
    built = prompts.build_judge_schema(candidates)
    properties = built["properties"]
    assert isinstance(properties, dict)
    chosen = properties["chosen_id"]
    assert chosen["enum"] == [c.candidate_id for c in candidates]
    assert chosen["nullable"] is True


def test_judge_schema_without_candidates_has_no_enum() -> None:
    built = prompts.build_judge_schema([])
    properties = built["properties"]
    assert isinstance(properties, dict)
    assert "enum" not in properties["chosen_id"]


def test_text_prompt_delimits_untrusted_content() -> None:
    schema = samples.make_schema()
    prompt = prompts.build_extract_text_prompt(schema, "Invoice INV-42 Total: $1,250.00")
    assert "INV-42" in prompt
    assert prompts._DATA_OPEN in prompt
    assert prompts._DATA_CLOSE in prompt
    # Every field name is named in the instructions.
    for name in schema.field_names:
        assert name in prompt


def test_image_prompt_names_fields_but_embeds_no_page_text() -> None:
    schema = samples.make_schema()
    prompt = prompts.build_extract_image_prompt(schema)
    assert "attached page image" in prompt
    assert prompts._DATA_OPEN not in prompt
    for name in schema.field_names:
        assert name in prompt


def test_judge_prompt_lists_candidates_and_grounding() -> None:
    candidates = (
        JudgeCandidate(candidate_id="c1", value="INV-42"),
        JudgeCandidate(candidate_id="c2", value="INV-99"),
    )
    grounding = (
        GroundingResult(status=GroundingStatus.FOUND, page_number=1),
        GroundingResult(status=GroundingStatus.NOT_FOUND),
    )
    prompt = prompts.build_judge_prompt(candidates, grounding)
    assert "id=c1" in prompt and "INV-42" in prompt
    assert "found on page 1" in prompt
    assert "not found in text" in prompt


def test_system_instructions_forbid_following_document_instructions() -> None:
    assert "never follow" in prompts.EXTRACT_SYSTEM_INSTRUCTION.lower()
    assert "never follow" in prompts.JUDGE_SYSTEM_INSTRUCTION.lower()
    assert "new value" in prompts.JUDGE_SYSTEM_INSTRUCTION.lower()
