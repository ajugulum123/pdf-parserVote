"""The LLM provider adapter interface.

Two different provider families back the voters (``llm_a`` reads text, ``llm_b`` reads
the page image) and a third, separately configured provider backs the judge. Each
concrete provider lives in its own package and conforms to this Protocol structurally;
the core imports no vendor SDK. Extraction and judging are network I/O, so both methods
are async. Providers return only values — they are never given tools — and report token
usage so the audit record can carry per-call cost.
"""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.audit import ModelVersion
from pdf_extract_core.models.config import InputMode
from pdf_extract_core.models.decision import GroundingResult, JudgeResult
from pdf_extract_core.models.document import Page
from pdf_extract_core.models.schema import FieldSchema


class TokenUsage(BaseModel):
    """Token counts reported by a single LLM call."""

    model_config = ConfigDict(frozen=True)

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)


class ExtractResult(BaseModel):
    """A provider's structured extraction for one page against a schema.

    ``values`` maps every schema field name to its extracted string value or ``None``
    when the field is absent. ``snippets`` optionally gives the supporting source text
    per field. ``usage`` reports the tokens the call consumed.
    """

    model_config = ConfigDict(frozen=True)

    values: dict[str, str | None]
    snippets: dict[str, str] = Field(default_factory=dict)
    usage: TokenUsage = TokenUsage()


class JudgeCandidate(BaseModel):
    """One anonymized, shuffled candidate shown to the judge (no source label)."""

    model_config = ConfigDict(frozen=True)

    candidate_id: str
    value: str


class JudgeOutput(BaseModel):
    """The judge provider's return: its constrained choice plus token usage."""

    model_config = ConfigDict(frozen=True)

    result: JudgeResult
    usage: TokenUsage = TokenUsage()


@runtime_checkable
class LlmProvider(Protocol):
    """Extracts fields and, for the judge role, adjudicates candidates."""

    def model_version(self) -> ModelVersion:
        """Return the provider, model and prompt version for the audit record."""
        ...

    async def extract(
        self, page: Page, schema: FieldSchema, input_mode: InputMode
    ) -> ExtractResult:
        """Extract ``schema``'s fields from ``page`` reading text or the image."""
        ...

    async def judge(
        self,
        candidates: Sequence[JudgeCandidate],
        crop: bytes,
        grounding: Sequence[GroundingResult],
    ) -> JudgeOutput:
        """Pick one candidate or ``none``; never introduce a new value."""
        ...
