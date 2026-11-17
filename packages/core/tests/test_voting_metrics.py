"""Tests for the "parser X, both LLMs Y" signal and its per-doc-type rate."""

from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.voting.metrics import (
    is_parser_outvoted,
    parser_outvoted_rate,
    parser_outvoted_rate_by_doc_type,
)


def _v(source: VoteSource, value: str) -> Vote:
    return Vote.value(source, raw_value=value, normalized_value=value)


def _abstain(source: VoteSource) -> Vote:
    return Vote.abstain(source, "none")


def _outvoted() -> tuple[Vote, ...]:
    return (_v(VoteSource.PARSER, "x"), _v(VoteSource.LLM_A, "y"), _v(VoteSource.LLM_B, "y"))


def _agreement() -> tuple[Vote, ...]:
    return (_v(VoteSource.PARSER, "x"), _v(VoteSource.LLM_A, "x"), _v(VoteSource.LLM_B, "x"))


def test_detects_parser_outvoted() -> None:
    assert is_parser_outvoted(_outvoted()) is True


def test_agreement_is_not_outvoted() -> None:
    assert is_parser_outvoted(_agreement()) is False


def test_llms_disagree_is_not_outvoted() -> None:
    votes = (_v(VoteSource.PARSER, "x"), _v(VoteSource.LLM_A, "y"), _v(VoteSource.LLM_B, "z"))
    assert is_parser_outvoted(votes) is False


def test_parser_abstain_is_not_outvoted() -> None:
    votes = (_abstain(VoteSource.PARSER), _v(VoteSource.LLM_A, "y"), _v(VoteSource.LLM_B, "y"))
    assert is_parser_outvoted(votes) is False


def test_missing_second_voter_is_not_outvoted() -> None:
    votes = (_v(VoteSource.PARSER, "x"), _v(VoteSource.LLM_A, "y"))
    assert is_parser_outvoted(votes) is False


def test_rate_over_decisions() -> None:
    decisions = [_outvoted(), _agreement(), _outvoted(), _agreement()]
    assert parser_outvoted_rate(decisions) == 0.5


def test_rate_is_zero_for_empty() -> None:
    assert parser_outvoted_rate([]) == 0.0


def test_rate_by_doc_type() -> None:
    rates = parser_outvoted_rate_by_doc_type(
        {
            "invoice": [_outvoted(), _outvoted(), _agreement()],
            "receipt": [_agreement(), _agreement()],
        }
    )
    assert rates["invoice"] == 2 / 3
    assert rates["receipt"] == 0.0
