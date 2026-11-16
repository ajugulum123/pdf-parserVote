"""The per-document audit record: every gate decision, decision and cost.

One :class:`AuditRecord` is produced per document. It records every gate decision with
its reason, every :class:`FieldDecision`, the model/prompt and OCR/PDF-library versions
in play, and the tokens and cost of every OCR or LLM call. Costs are computed from a
dated price book (see :mod:`pdf_extract_core.pricing`), never from literals here.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.decision import FieldDecision


class ComponentVersion(BaseModel):
    """A pinned component and its version, e.g. the OCR engine or PDF library."""

    model_config = ConfigDict(frozen=True)

    name: str
    version: str


class ModelVersion(BaseModel):
    """The model and prompt version a role ran with."""

    model_config = ConfigDict(frozen=True)

    role: str
    provider: str
    model_name: str
    prompt_version: str


class VersionInfo(BaseModel):
    """The versions recorded in an audit record for determinism."""

    model_config = ConfigDict(frozen=True)

    python: str
    pdf_library: ComponentVersion | None = None
    ocr_engine: ComponentVersion | None = None
    models: tuple[ModelVersion, ...] = ()


class CallKind(StrEnum):
    """Which kind of adapter call a usage row describes."""

    OCR = "ocr"
    LLM_EXTRACT = "llm_extract"
    LLM_JUDGE = "llm_judge"


class CallUsage(BaseModel):
    """Tokens, timing and computed cost for a single OCR or LLM call.

    ``cost`` is ``None`` when the model is absent from the price book — an unknown
    price is never guessed. OCR calls carry zero tokens (OCR is priced per page later).
    """

    model_config = ConfigDict(frozen=True)

    call_id: str
    kind: CallKind
    source: str
    model_name: str | None = None
    prompt_version: str | None = None
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cached_tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    timestamp: datetime
    cost: Decimal | None = None
    price_as_of: str | None = None

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class GateDecision(BaseModel):
    """One gate's decision, with the reason behind it."""

    model_config = ConfigDict(frozen=True)

    gate: str
    outcome: str
    reason: str
    timestamp: datetime
    field_name: str | None = None
    page_number: int | None = None


class AuditRecord(BaseModel):
    """The complete evidence trail for one document."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    client_id: str
    versions: VersionInfo
    gate_decisions: tuple[GateDecision, ...] = ()
    field_decisions: tuple[FieldDecision, ...] = ()
    usages: tuple[CallUsage, ...] = ()
    started_at: datetime
    finished_at: datetime

    @property
    def total_cost(self) -> Decimal | None:
        """Sum of known call costs, or ``None`` when no cost could be computed."""
        known = [u.cost for u in self.usages if u.cost is not None]
        if not known:
            return None
        return sum(known, Decimal("0"))
