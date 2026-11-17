"""Tests for the gate glue: it grounds candidates then calls the decision table."""

from pdf_extract_core.models.decision import GroundingStatus
from pdf_extract_core.models.document import OcrResult, OcrWord, Page
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.models.schema import FieldSpec, FieldType, Normalization
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.voting.gate import FieldVotes, gate_field
from pdf_extract_core.voting.policy import VotingPolicy
from pdf_extract_core.voting.table import VotingAction


def _page(text: str, words: tuple[OcrWord, ...] = ()) -> Page:
    return Page(
        page_number=1,
        image_key="k",
        image_width=1000,
        image_height=1400,
        dpi=200,
        text_layer=text,
        ocr=OcrResult(words=words) if words else None,
    )


def _spec(*, critical: bool, rule: Normalization = Normalization.TRIM_CASEFOLD) -> FieldSpec:
    return FieldSpec(name="f", type=FieldType.STRING, normalization=rule, critical=critical)


def _vote(source: VoteSource, raw: str, norm: str) -> Vote:
    return Vote.value(source, raw_value=raw, normalized_value=norm)


def test_accepted_field_carries_grounding_evidence() -> None:
    page = _page("Reference ABC-1 appears here")
    votes = FieldVotes(
        parser=Vote.abstain(VoteSource.PARSER, "none"),
        llm_a=_vote(VoteSource.LLM_A, "ABC-1", "abc-1"),
        llm_b=_vote(VoteSource.LLM_B, "ABC-1", "abc-1"),
    )
    gated = gate_field(_spec(critical=True), votes, page, VotingPolicy())
    assert gated.decision.action is VotingAction.ACCEPT
    assert gated.grounding.found is True
    assert gated.grounding.snippet == "ABC-1"


def test_critical_agreement_ungrounded_escalates_with_not_found() -> None:
    page = _page("nothing matching on this page")
    votes = FieldVotes(
        parser=Vote.abstain(VoteSource.PARSER, "none"),
        llm_a=_vote(VoteSource.LLM_A, "ABC-1", "abc-1"),
        llm_b=_vote(VoteSource.LLM_B, "ABC-1", "abc-1"),
    )
    gated = gate_field(_spec(critical=True), votes, page, VotingPolicy())
    assert gated.decision.action is VotingAction.ESCALATE
    assert gated.grounding.status is GroundingStatus.NOT_FOUND


def test_gate_grounds_each_candidate_separately() -> None:
    # Low-stakes, parser abstains, LLMs disagree; only A's value is on the page.
    words = (OcrWord(text="$1,250.00", bbox=BoundingBox(x0=0, y0=0, x1=40, y1=20), confidence=0.9),)
    page = _page("Total $1,250.00", words)
    votes = FieldVotes(
        parser=Vote.abstain(VoteSource.PARSER, "none"),
        llm_a=_vote(VoteSource.LLM_A, "$1,250.00", "1250"),
        llm_b=_vote(VoteSource.LLM_B, "$1,299.00", "1299"),
    )
    spec = _spec(critical=False, rule=Normalization.CURRENCY)
    gated = gate_field(spec, votes, page, VotingPolicy())
    assert gated.decision.action is VotingAction.ACCEPT
    assert gated.decision.value == "1250"
    assert gated.grounding_by_value["1250"].found is True
    assert gated.grounding_by_value["1299"].found is False
