import pytest
from pydantic import ValidationError

from pdf_extract_core.models.vote import Vote, VoteSource


def test_value_vote() -> None:
    vote = Vote.value(VoteSource.LLM_A, "INV-42", "inv-42", snippet="INV-42", page_number=1)
    assert vote.abstained is False
    assert vote.raw_value == "INV-42"
    assert vote.normalized_value == "inv-42"
    assert vote.snippet == "INV-42"
    assert vote.page_number == 1
    assert vote.abstain_reason is None


def test_abstain_vote() -> None:
    vote = Vote.abstain(VoteSource.PARSER, "nothing matched")
    assert vote.abstained is True
    assert vote.raw_value is None
    assert vote.normalized_value is None
    assert vote.abstain_reason == "nothing matched"


def test_abstain_requires_reason() -> None:
    with pytest.raises(ValidationError):
        Vote(source=VoteSource.PARSER, abstained=True)


def test_abstain_carries_no_value() -> None:
    with pytest.raises(ValidationError):
        Vote(source=VoteSource.PARSER, abstained=True, raw_value="x", abstain_reason="r")


def test_value_vote_requires_raw_value() -> None:
    with pytest.raises(ValidationError):
        Vote(source=VoteSource.LLM_A, normalized_value="x")


def test_value_vote_rejects_abstain_reason() -> None:
    with pytest.raises(ValidationError):
        Vote(source=VoteSource.LLM_A, raw_value="x", abstain_reason="nope")


def test_vote_is_frozen() -> None:
    vote = Vote.abstain(VoteSource.LLM_B, "reason")
    with pytest.raises(ValidationError):
        vote.abstained = False


def test_vote_source_values() -> None:
    assert {s.value for s in VoteSource} == {"parser", "llm_a", "llm_b"}
