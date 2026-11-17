"""The per-field voting decision table as a pure function.

:func:`decide_field` takes the three votes (parser, LLM A, LLM B — B may be ``None`` when
it was skipped on a clean page), a map of which normalized candidate values are grounded,
and the field spec, and returns a :class:`VotingDecision`: accept a value, escalate to the
judge, or reject. It performs no I/O and holds no state, so every row of the decision
table and every critical/low-stakes rule is exhaustively testable.

Decision table (parser / LLM A / LLM B):

====== ====== ====== ===========================================
Parser LLM A  LLM B  Outcome
====== ====== ====== ===========================================
X      X      X      Accept
X      X      Y      Accept X, log B's miss
X      Y      Y      Escalate (parser outvoted by both LLMs)
—      X      X      Accept if grounded, else escalate
—      X      Y      Accept the one grounded value, else escalate
X      Y      Z      Escalate
====== ====== ====== ===========================================

Rules layered on top:

* **Critical fields** accept only on (parser + at least one LLM) or (both LLMs agree *and*
  grounded). A value backed by LLM votes alone is never accepted without grounding, and a
  single LLM value is never enough.
* **Low-stakes fields** additionally accept agreement between the two LLMs (grounding not
  required) and, when the parser abstains and the LLMs disagree, the single grounded value.
* The parser never decides alone: a value only the parser produced always escalates.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from pdf_extract_core.models.schema import FieldSpec
from pdf_extract_core.models.vote import Vote, VoteSource


class VotingAction(StrEnum):
    """What the gate decided for one field."""

    ACCEPT = "accept"
    ESCALATE = "escalate"
    REJECT = "reject"


@dataclass(frozen=True)
class VotingDecision:
    """The gate's verdict for one field.

    ``value``/``raw_value`` are set only on ACCEPT (the normalized value to store and the
    raw surface form for evidence). ``missed`` names voters that disagreed with an accepted
    value (logged, per "accept X, log B's miss"). ``parser_outvoted`` flags the "parser X,
    both LLMs Y" pattern for the per-document-type metric.
    """

    action: VotingAction
    reason: str
    value: str | None = None
    raw_value: str | None = None
    missed: tuple[VoteSource, ...] = ()
    parser_outvoted: bool = False


def decide_field(
    *,
    parser: Vote,
    llm_a: Vote,
    llm_b: Vote | None,
    spec: FieldSpec,
    grounded: Mapping[str, bool],
    critical: bool | None = None,
) -> VotingDecision:
    """Decide one field from its votes and which candidate values are grounded.

    ``grounded`` maps a normalized value to whether it was found on the page. ``critical``
    overrides ``spec.critical`` when given (tests use it); otherwise the spec decides.
    """
    is_critical = spec.critical if critical is None else critical
    p, a, b = parser.normalized_value, _norm(llm_a), _norm(llm_b)

    if p is None and a is None and b is None:
        return VotingDecision(VotingAction.REJECT, "all voters abstained")

    # Parser agrees with at least one LLM → strong majority, accept (table rows X X X / X X Y).
    if p is not None and p in (a, b):
        missed = tuple(
            src
            for src, val in ((VoteSource.LLM_A, a), (VoteSource.LLM_B, b))
            if val is not None and val != p
        )
        reason = "parser and both LLMs agree" if not missed else "parser and one LLM agree"
        return VotingDecision(
            VotingAction.ACCEPT, reason, value=p, raw_value=parser.raw_value, missed=missed
        )

    # Parser voted but disagrees with every LLM that voted (table rows X Y Y / X Y Z).
    if p is not None:
        outvoted = a is not None and a == b
        reason = (
            "parser outvoted by both LLMs (bad text layer?)"
            if outvoted
            else "parser disagrees with the LLMs"
        )
        return VotingDecision(VotingAction.ESCALATE, reason, parser_outvoted=outvoted)

    # Parser abstained: decide on the two LLMs.
    if a is not None and a == b:
        if not is_critical:
            return VotingDecision(
                VotingAction.ACCEPT,
                "both LLMs agree (low-stakes)",
                value=a,
                raw_value=llm_a.raw_value,
            )
        if grounded.get(a, False):
            return VotingDecision(
                VotingAction.ACCEPT,
                "both LLMs agree and grounded",
                value=a,
                raw_value=llm_a.raw_value,
            )
        return VotingDecision(
            VotingAction.ESCALATE, "both LLMs agree but critical field is not grounded"
        )

    # Parser abstained and the LLMs disagree (or only one voted).
    if is_critical:
        return VotingDecision(
            VotingAction.ESCALATE, "critical field lacks parser or two-LLM support"
        )
    return _single_grounded(llm_a, llm_b, a, b, grounded)


def _single_grounded(
    llm_a: Vote, llm_b: Vote | None, a: str | None, b: str | None, grounded: Mapping[str, bool]
) -> VotingDecision:
    """Low-stakes, parser abstained, LLMs disagree: accept iff exactly one is grounded."""
    grounded_votes = [
        (val, vote)
        for val, vote in ((a, llm_a), (b, llm_b))
        if val is not None and vote is not None and grounded.get(val, False)
    ]
    distinct = {val for val, _ in grounded_votes}
    if len(distinct) == 1:
        val, vote = grounded_votes[0]
        return VotingDecision(
            VotingAction.ACCEPT,
            "single grounded LLM value (low-stakes)",
            value=val,
            raw_value=vote.raw_value,
        )
    return VotingDecision(VotingAction.ESCALATE, "no single grounded low-stakes value")


def _norm(vote: Vote | None) -> str | None:
    return vote.normalized_value if vote is not None else None
