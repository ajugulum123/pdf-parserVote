"""Exhaustive tests for the pure voting decision table.

Every row of the decision table, the critical and low-stakes rules, and the edge cases
not drawn in the table (parser alone, a skipped second voter, all abstain) are covered.
"""

import pytest

from pdf_extract_core.models.schema import FieldSpec, FieldType, Normalization
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.voting.table import VotingAction, VotingDecision, decide_field


def _spec(*, critical: bool) -> FieldSpec:
    return FieldSpec(
        name="f",
        type=FieldType.STRING,
        normalization=Normalization.TRIM_CASEFOLD,
        critical=critical,
    )


def _v(source: VoteSource, value: str) -> Vote:
    return Vote.value(source, raw_value=value, normalized_value=value)


def _abstain(source: VoteSource) -> Vote:
    return Vote.abstain(source, "no value")


def _decide(
    parser: Vote,
    a: Vote,
    b: Vote | None,
    *,
    critical: bool = False,
    grounded: dict[str, bool] | None = None,
) -> VotingDecision:
    return decide_field(
        parser=parser,
        llm_a=a,
        llm_b=b,
        spec=_spec(critical=critical),
        grounded=grounded or {},
    )


P, A, B = VoteSource.PARSER, VoteSource.LLM_A, VoteSource.LLM_B


# --- Table row: X X X ------------------------------------------------------- #
def test_all_three_agree_accepts() -> None:
    d = _decide(_v(P, "x"), _v(A, "x"), _v(B, "x"))
    assert d.action is VotingAction.ACCEPT
    assert d.value == "x"
    assert d.missed == ()
    assert d.parser_outvoted is False


# --- Table row: X X Y (accept X, log B's miss) ------------------------------ #
def test_parser_and_a_agree_logs_b_miss() -> None:
    d = _decide(_v(P, "x"), _v(A, "x"), _v(B, "y"))
    assert d.action is VotingAction.ACCEPT
    assert d.value == "x"
    assert d.missed == (VoteSource.LLM_B,)


def test_parser_and_b_agree_logs_a_miss() -> None:
    d = _decide(_v(P, "x"), _v(A, "y"), _v(B, "x"))
    assert d.action is VotingAction.ACCEPT
    assert d.value == "x"
    assert d.missed == (VoteSource.LLM_A,)


# --- Table row: X Y Y (parser outvoted) ------------------------------------- #
def test_both_llms_agree_against_parser_escalates() -> None:
    d = _decide(_v(P, "x"), _v(A, "y"), _v(B, "y"))
    assert d.action is VotingAction.ESCALATE
    assert d.parser_outvoted is True


# --- Table row: X Y Z (all distinct) ---------------------------------------- #
def test_all_distinct_escalates() -> None:
    d = _decide(_v(P, "x"), _v(A, "y"), _v(B, "z"))
    assert d.action is VotingAction.ESCALATE
    assert d.parser_outvoted is False


# --- Table row: abstain X X ------------------------------------------------- #
def test_abstain_both_llms_agree_critical_grounded_accepts() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _v(B, "x"), critical=True, grounded={"x": True})
    assert d.action is VotingAction.ACCEPT
    assert d.value == "x"


def test_abstain_both_llms_agree_critical_ungrounded_escalates() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _v(B, "x"), critical=True, grounded={"x": False})
    assert d.action is VotingAction.ESCALATE


def test_abstain_both_llms_agree_lowstakes_accepts_without_grounding() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _v(B, "x"), critical=False, grounded={"x": False})
    assert d.action is VotingAction.ACCEPT
    assert d.value == "x"


# --- Table row: abstain X Y ------------------------------------------------- #
def test_abstain_llms_disagree_lowstakes_one_grounded_accepts_it() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _v(B, "y"), critical=False, grounded={"x": True})
    assert d.action is VotingAction.ACCEPT
    assert d.value == "x"
    assert d.raw_value == "x"


def test_abstain_llms_disagree_lowstakes_other_grounded_accepts_it() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _v(B, "y"), critical=False, grounded={"y": True})
    assert d.action is VotingAction.ACCEPT
    assert d.value == "y"


def test_abstain_llms_disagree_lowstakes_both_grounded_escalates() -> None:
    d = _decide(
        _abstain(P), _v(A, "x"), _v(B, "y"), critical=False, grounded={"x": True, "y": True}
    )
    assert d.action is VotingAction.ESCALATE


def test_abstain_llms_disagree_lowstakes_none_grounded_escalates() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _v(B, "y"), critical=False, grounded={})
    assert d.action is VotingAction.ESCALATE


def test_abstain_llms_disagree_critical_always_escalates() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _v(B, "y"), critical=True, grounded={"x": True})
    assert d.action is VotingAction.ESCALATE


# --- Edge: all abstain ------------------------------------------------------ #
def test_all_abstain_rejects() -> None:
    d = _decide(_abstain(P), _abstain(A), _abstain(B))
    assert d.action is VotingAction.REJECT
    assert d.value is None


# --- Edge: parser alone (never decides) ------------------------------------- #
def test_parser_only_escalates() -> None:
    d = _decide(_v(P, "x"), _abstain(A), _abstain(B), critical=False, grounded={"x": True})
    assert d.action is VotingAction.ESCALATE


# --- Edge: parser + one LLM, other abstains --------------------------------- #
def test_parser_and_single_llm_agree_accepts() -> None:
    d = _decide(_v(P, "x"), _v(A, "x"), _abstain(B))
    assert d.action is VotingAction.ACCEPT
    assert d.value == "x"
    assert d.missed == ()


def test_parser_and_single_llm_disagree_escalates() -> None:
    d = _decide(_v(P, "x"), _v(A, "y"), _abstain(B))
    assert d.action is VotingAction.ESCALATE
    assert d.parser_outvoted is False


# --- Edge: parser abstains, single LLM only --------------------------------- #
def test_abstain_single_llm_critical_escalates() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _abstain(B), critical=True, grounded={"x": True})
    assert d.action is VotingAction.ESCALATE


def test_abstain_single_llm_lowstakes_grounded_accepts() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _abstain(B), critical=False, grounded={"x": True})
    assert d.action is VotingAction.ACCEPT
    assert d.value == "x"


def test_abstain_single_llm_lowstakes_ungrounded_escalates() -> None:
    d = _decide(_abstain(P), _v(A, "x"), _abstain(B), critical=False, grounded={"x": False})
    assert d.action is VotingAction.ESCALATE


# --- Edge: second voter skipped (llm_b is None) ----------------------------- #
def test_skipped_second_voter_parser_and_a_agree_accepts() -> None:
    d = decide_field(
        parser=_v(P, "x"),
        llm_a=_v(A, "x"),
        llm_b=None,
        spec=_spec(critical=True),
        grounded={},
    )
    assert d.action is VotingAction.ACCEPT
    assert d.value == "x"
    assert d.missed == ()


def test_skipped_second_voter_parser_abstains_single_llm_critical_escalates() -> None:
    d = decide_field(
        parser=_abstain(P),
        llm_a=_v(A, "x"),
        llm_b=None,
        spec=_spec(critical=True),
        grounded={"x": True},
    )
    assert d.action is VotingAction.ESCALATE


# --- The critical override argument ----------------------------------------- #
@pytest.mark.parametrize("critical", [True, False])
def test_critical_override_applies(critical: bool) -> None:
    # abstain / x / x, grounded=False: critical escalates, low-stakes accepts.
    d = decide_field(
        parser=_abstain(P),
        llm_a=_v(A, "x"),
        llm_b=_v(B, "x"),
        spec=_spec(critical=not critical),  # spec disagrees; override wins
        grounded={"x": False},
        critical=critical,
    )
    if critical:
        assert d.action is VotingAction.ESCALATE
    else:
        assert d.action is VotingAction.ACCEPT
