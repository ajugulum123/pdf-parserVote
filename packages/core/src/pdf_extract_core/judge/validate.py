"""Strict validation of the judge's output.

The judge is constrained to pick one of the candidate values or answer ``none``; it may
never introduce a new value and must cite the snippet that supports its pick. Anything that
violates those constraints — a value absent from the candidate set, or (when required) a
missing citation — is malformed and counts as ``none``. :func:`validate_judge_result`
returns a clean :class:`JudgeResult`: either the provider's valid pick, or a ``none`` result
carrying the reason it was rejected.
"""

from collections.abc import Iterable

from pdf_extract_core.adapters.llm import JudgeCandidate
from pdf_extract_core.models.decision import JudgeResult


def validate_judge_result(
    result: JudgeResult,
    candidates: Iterable[JudgeCandidate],
    *,
    require_citation: bool = True,
) -> JudgeResult:
    """Return ``result`` if it obeys the judge constraints, else a ``none`` result.

    Rejection reasons (all mapped to ``none``): the pick is not one of ``candidates``
    (no-new-values rule), or ``require_citation`` and the pick cites no snippet.
    """
    if result.chosen_value is None:
        return JudgeResult(chosen_value=None, reason=result.reason or "judge chose none")

    values = {candidate.value for candidate in candidates}
    if result.chosen_value not in values:
        return _none("judge returned a value that was not among the candidates")
    if require_citation and not (result.snippet and result.snippet.strip()):
        return _none("judge pick cited no supporting snippet")
    return result


def _none(reason: str) -> JudgeResult:
    return JudgeResult(chosen_value=None, reason=reason)
