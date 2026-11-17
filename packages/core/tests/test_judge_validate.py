"""Strict validation of judge output: no new values, cited snippet, malformed → none."""

from pdf_extract_core.adapters.llm import JudgeCandidate
from pdf_extract_core.judge.validate import validate_judge_result
from pdf_extract_core.models.decision import JudgeResult

CANDIDATES = (
    JudgeCandidate(candidate_id="cand-0", value="INV-42"),
    JudgeCandidate(candidate_id="cand-1", value="INV-43"),
)


def test_valid_pick_passes_through() -> None:
    result = JudgeResult(chosen_value="INV-42", snippet="Invoice INV-42", page_number=1)
    assert validate_judge_result(result, CANDIDATES) is result


def test_none_stays_none() -> None:
    out = validate_judge_result(JudgeResult(chosen_value=None, reason="unclear"), CANDIDATES)
    assert out.chosen_value is None
    assert out.reason == "unclear"


def test_new_value_is_rejected_as_none() -> None:
    # The judge must never introduce a value absent from the candidate set.
    result = JudgeResult(chosen_value="INV-99", snippet="INV-99")
    out = validate_judge_result(result, CANDIDATES)
    assert out.chosen_value is None
    assert "not among the candidates" in out.reason


def test_missing_citation_is_rejected_as_none() -> None:
    result = JudgeResult(chosen_value="INV-42", snippet=None)
    out = validate_judge_result(result, CANDIDATES)
    assert out.chosen_value is None
    assert "snippet" in out.reason


def test_blank_citation_is_rejected_as_none() -> None:
    result = JudgeResult(chosen_value="INV-42", snippet="   ")
    assert validate_judge_result(result, CANDIDATES).chosen_value is None


def test_citation_not_required_when_disabled() -> None:
    result = JudgeResult(chosen_value="INV-42", snippet=None)
    out = validate_judge_result(result, CANDIDATES, require_citation=False)
    assert out.chosen_value == "INV-42"
