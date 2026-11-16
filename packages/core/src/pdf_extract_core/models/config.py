"""Model configuration: the three LLM roles and their per-role model specs.

Model names and providers live only here (loaded from configuration), never in
pipeline logic. There are three independently configured roles: the two voters
``llm_a`` and ``llm_b`` (decorrelated by input mode) and a separately configured
``judge`` used from Phase 4.
"""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

InputMode = Literal["text", "image"]
"""Which representation of a page an extraction call reads."""


class ModelRole(StrEnum):
    """The configured LLM roles in the pipeline."""

    LLM_A = "llm_a"
    LLM_B = "llm_b"
    JUDGE = "judge"


class ModelSpec(BaseModel):
    """How one role is configured: provider, model name and prompt version.

    ``input_mode`` applies to the voter roles (``llm_a`` reads text, ``llm_b`` reads
    the page image); the judge leaves it unset.
    """

    model_config = ConfigDict(frozen=True)

    provider: str = Field(min_length=1)
    model_name: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    input_mode: InputMode | None = None


class ModelConfig(BaseModel):
    """The configured model for each role, judge separate from the two voters."""

    model_config = ConfigDict(frozen=True)

    llm_a: ModelSpec
    llm_b: ModelSpec
    judge: ModelSpec

    def spec(self, role: ModelRole) -> ModelSpec:
        return {
            ModelRole.LLM_A: self.llm_a,
            ModelRole.LLM_B: self.llm_b,
            ModelRole.JUDGE: self.judge,
        }[role]
