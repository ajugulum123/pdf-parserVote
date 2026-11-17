"""Tunable policy for judge escalation and the human fallback.

All client-specific levers for Phase 4 live here (never hardcoded in the judge logic):
the candidate-shuffle seed (seedable for reproducible tests), whether a judge pick must
cite a snippet to count, whether a critical field the judge resolves alone is still sent
to a human, and how much context to keep around a cropped region. The pipeline threads one
:class:`JudgePolicy` (nested in :class:`~pdf_extract_core.voting.policy.VotingPolicy`) so a
run stays reproducible from its configuration.
"""

from pydantic import BaseModel, ConfigDict, Field


class JudgePolicy(BaseModel):
    """How the judge adjudicates candidates and when a human is pulled in."""

    model_config = ConfigDict(frozen=True)

    shuffle_seed: int | None = None
    """Seed for the candidate shuffle. ``None`` shuffles nondeterministically (production);
    tests set it so the anonymized order is reproducible."""

    require_citation: bool = True
    """A judge pick must cite a non-empty snippet; a pick without one is treated as
    malformed and counts as ``none`` (the build plan requires the judge to cite its source)."""

    review_judge_resolved_critical: bool = False
    """When ``True``, a *critical* field the judge resolved alone is still sent to human
    review even if its pick grounded. Off by default: a grounded judge pick is accepted."""

    crop_padding_px: int = Field(default=24, ge=0)
    """Context margin, in image pixels, added around the grounded region before cropping."""
