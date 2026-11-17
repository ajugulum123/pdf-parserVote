"""Tunable policy for the voting gate.

All client-specific levers live here (never hardcoded in the gate logic): the
normalization synonym map, the grounding fuzzy threshold, whether the second LLM voter may
be skipped on a clean page, and the :class:`~pdf_extract_core.judge.policy.JudgePolicy` for
Phase-4 escalation. One frozen :class:`VotingPolicy` is passed through the pipeline so a run
is reproducible from its configuration.
"""

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.grounding import GroundingConfig
from pdf_extract_core.judge.policy import JudgePolicy
from pdf_extract_core.normalize import NormalizationConfig


class VotingPolicy(BaseModel):
    """How the gate normalizes, grounds and decides."""

    model_config = ConfigDict(frozen=True)

    normalization: NormalizationConfig = Field(default_factory=NormalizationConfig)
    grounding: GroundingConfig = Field(default_factory=GroundingConfig)
    skip_second_voter_on_clean: bool = True
    judge: JudgePolicy = Field(default_factory=JudgePolicy)
