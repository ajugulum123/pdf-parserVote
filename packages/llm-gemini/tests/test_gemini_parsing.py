"""Unit tests for the pure response parsers."""

import json

from gemini_fakes import FakeUsage

from pdf_extract_core.adapters.llm import JudgeCandidate
from pdf_extract_core.testing import samples
from pdf_extract_llm_gemini import parsing


def test_parse_extract_covers_every_field_with_values_and_snippets() -> None:
    schema = samples.make_schema()
    text = json.dumps(
        {
            "invoice_number": {"value": "INV-42", "snippet": "Invoice INV-42"},
            "total": {"value": "$1,250.00", "snippet": "Total: $1,250.00"},
            "notes": {"value": None, "snippet": ""},
        }
    )
    values, snippets = parsing.parse_extract(text, schema)
    assert values == {"invoice_number": "INV-42", "total": "$1,250.00", "notes": None}
    assert snippets == {"invoice_number": "Invoice INV-42", "total": "Total: $1,250.00"}


def test_parse_extract_fills_missing_or_malformed_fields_with_none() -> None:
    schema = samples.make_schema()
    # "total" missing entirely; "notes" not an object.
    text = json.dumps({"invoice_number": {"value": "INV-42", "snippet": "x"}, "notes": "oops"})
    values, _snippets = parsing.parse_extract(text, schema)
    assert set(values) == set(schema.field_names)
    assert values["total"] is None
    assert values["notes"] is None


def test_parse_extract_coerces_non_string_scalars() -> None:
    schema = samples.make_schema()
    text = json.dumps({"invoice_number": {"value": 42, "snippet": ""}, "total": {"value": True}})
    values, _ = parsing.parse_extract(text, schema)
    assert values["invoice_number"] == "42"
    assert values["total"] == "true"


def test_parse_extract_handles_non_json_as_all_none() -> None:
    schema = samples.make_schema()
    values, snippets = parsing.parse_extract("not json at all", schema)
    assert all(v is None for v in values.values())
    assert snippets == {}
    assert set(values) == set(schema.field_names)


def test_parse_judge_maps_chosen_id_to_candidate_value() -> None:
    candidates = [JudgeCandidate(candidate_id="c1", value="INV-42")]
    text = json.dumps({"chosen_id": "c1", "snippet": "near total", "reason": "matches crop"})
    result = parsing.parse_judge(text, candidates)
    assert result.chosen_value == "INV-42"
    assert result.snippet == "near total"
    assert result.reason == "matches crop"


def test_parse_judge_unknown_id_returns_none() -> None:
    candidates = [JudgeCandidate(candidate_id="c1", value="INV-42")]
    result = parsing.parse_judge(json.dumps({"chosen_id": "c9", "reason": "?"}), candidates)
    assert result.chosen_value is None
    assert result.chose_none


def test_parse_judge_null_choice_returns_none() -> None:
    candidates = [JudgeCandidate(candidate_id="c1", value="INV-42")]
    result = parsing.parse_judge(json.dumps({"chosen_id": None, "reason": "nothing"}), candidates)
    assert result.chosen_value is None
    assert result.reason == "nothing"


def test_parse_judge_empty_response_returns_none() -> None:
    result = parsing.parse_judge(None, [JudgeCandidate(candidate_id="c1", value="x")])
    assert result.chosen_value is None


def test_parse_usage_reads_token_counts() -> None:
    usage = parsing.parse_usage(FakeUsage(prompt_token_count=100, candidates_token_count=20))
    assert usage.input_tokens == 100
    assert usage.output_tokens == 20
    assert usage.cached_tokens == 10


def test_parse_usage_missing_metadata_defaults_to_zero() -> None:
    usage = parsing.parse_usage(None)
    assert usage.input_tokens == 0
    assert usage.output_tokens == 0
    assert usage.cached_tokens == 0


def test_build_extract_result_assembles_values_and_usage() -> None:
    schema = samples.make_schema()
    text = json.dumps({name: {"value": "V", "snippet": "S"} for name in schema.field_names})
    result = parsing.build_extract_result(text, FakeUsage(), schema)
    assert set(result.values) == set(schema.field_names)
    assert result.usage.input_tokens == 1200
