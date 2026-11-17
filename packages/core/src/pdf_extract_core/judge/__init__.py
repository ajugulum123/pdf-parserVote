"""Judge escalation: crop, anonymized candidates, strict validation and adjudication.

A constrained judge resolves fields the voting gate could not. It sees a crop of the
relevant page region, the candidate values anonymized and shuffled, and the grounding for
each; it may only pick a candidate or answer ``none``, and its pick is re-grounded before
acceptance. This package holds that logic plus read-side audit hooks; the review fallback
lives in :mod:`pdf_extract_core.review`.
"""

from pdf_extract_core.judge.candidates import JudgeContext, build_candidates
from pdf_extract_core.judge.crop import crop_page_image, select_crop_bbox
from pdf_extract_core.judge.escalate import JudgeOutcome, ReviewReason, adjudicate
from pdf_extract_core.judge.metrics import (
    JudgeSample,
    judge_source_wins,
    sample_judge_decisions,
    winning_sources,
)
from pdf_extract_core.judge.policy import JudgePolicy
from pdf_extract_core.judge.validate import validate_judge_result

__all__ = [
    "JudgeContext",
    "JudgeOutcome",
    "JudgePolicy",
    "JudgeSample",
    "ReviewReason",
    "adjudicate",
    "build_candidates",
    "crop_page_image",
    "judge_source_wins",
    "sample_judge_decisions",
    "select_crop_bbox",
    "validate_judge_result",
    "winning_sources",
]
