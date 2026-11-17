"""Typed request/response models for the service API.

All domain types (``Document``, ``FieldSchema``, ``AuditRecord``, ``ReviewItem``) come
straight from :mod:`pdf_extract_core`; this module only adds the thin request/response
envelopes the HTTP layer needs. The service carries no business logic — it wires core
adapters and drives :func:`pdf_extract_core.pipeline.run`.
"""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core import AuditRecord, Document, FieldSchema, ReviewItem
from pdf_extract_core.validation import (
    DateOrder,
    Pattern,
    RequiredField,
    SumEquals,
    ValidationRule,
    ValidationRuleSet,
)


class RunStatus(StrEnum):
    """Lifecycle of a pipeline run as seen over HTTP."""

    RUNNING = "running"
    AWAITING_REVIEW = "awaiting_review"
    COMPLETED = "completed"
    FAILED = "failed"


class FakeVoter(BaseModel):
    """Scripted output for one keyless voter (dev/local only, no API keys).

    ``values`` maps field name to the raw value the voter returns (``None`` = abstain);
    ``snippets`` optionally maps field name to the cited source snippet.
    """

    model_config = ConfigDict(frozen=True)

    values: dict[str, str | None] = Field(default_factory=dict)
    snippets: dict[str, str] = Field(default_factory=dict)


class FakeJudge(BaseModel):
    """Scripted behavior for the keyless judge: the candidate values it will accept."""

    model_config = ConfigDict(frozen=True)

    accepts: tuple[str, ...] = ()


class ProviderScript(BaseModel):
    """Keyless provider wiring for local runs without real API keys.

    When a run request carries this, the service builds fake LLM providers whose outputs
    are these scripted values. Real provider adapters (wired from the environment) replace
    it once API keys exist; the voting/judge decisions always stay in the core.
    """

    model_config = ConfigDict(frozen=True)

    llm_a: FakeVoter = FakeVoter()
    llm_b: FakeVoter = FakeVoter()
    judge: FakeJudge = FakeJudge()


# --------------------------------------------------------------------------- #
# Validation rule specs — a JSON-serializable surface over the core rule types
# (pdf_extract_core.validation). The kinds mirror the four core rules one-to-one.
# --------------------------------------------------------------------------- #
class RequiredFieldSpec(BaseModel):
    """The named field must carry a non-empty final value."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["required"] = "required"
    field: str
    message: str = ""

    def to_core(self) -> ValidationRule:
        return RequiredField(field=self.field, message=self.message)


class PatternSpec(BaseModel):
    """A present value for ``field`` must fully match ``pattern``."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["pattern"] = "pattern"
    field: str
    pattern: str
    message: str = ""

    def to_core(self) -> ValidationRule:
        return Pattern(field=self.field, pattern=self.pattern, message=self.message)


class DateOrderSpec(BaseModel):
    """``earlier`` must not fall after ``later`` when both dates are present."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["date_order"] = "date_order"
    earlier: str
    later: str
    message: str = ""

    def to_core(self) -> ValidationRule:
        return DateOrder(earlier=self.earlier, later=self.later, message=self.message)


class SumEqualsSpec(BaseModel):
    """The ``parts`` fields must sum to ``total`` within ``tolerance`` when all present."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["sum_equals"] = "sum_equals"
    total: str
    parts: tuple[str, ...] = Field(min_length=1)
    tolerance: Decimal = Decimal("0.01")
    message: str = ""

    def to_core(self) -> ValidationRule:
        return SumEquals(
            total=self.total, parts=self.parts, tolerance=self.tolerance, message=self.message
        )


RuleSpec = Annotated[
    RequiredFieldSpec | PatternSpec | DateOrderSpec | SumEqualsSpec,
    Field(discriminator="kind"),
]


class RuleSetSpec(BaseModel):
    """Validation rules keyed by document type, JSON-serializable for the wire."""

    model_config = ConfigDict(frozen=True)

    by_doc_type: dict[str, tuple[RuleSpec, ...]] = Field(default_factory=dict)

    def to_core(self) -> ValidationRuleSet:
        return ValidationRuleSet(
            by_doc_type={
                doc_type: tuple(spec.to_core() for spec in specs)
                for doc_type, specs in self.by_doc_type.items()
            }
        )


class RunRequest(BaseModel):
    """Start a pipeline run over one already-prepared document."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    document: Document
    schema_: FieldSchema = Field(alias="schema")
    providers: ProviderScript | None = None
    ruleset: RuleSetSpec | None = None
    blobs: dict[str, str] = Field(
        default_factory=dict,
        description="Base64-encoded blobs to seed the blob store, keyed by blob key.",
    )


class ReviewSubmission(BaseModel):
    """A reviewer's decision resolving one suspended review item."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    chosen_value: str | None
    reviewer_id: str = Field(min_length=1)
    note: str = ""


class RunState(BaseModel):
    """The current state of a run: status plus whatever that status carries."""

    model_config = ConfigDict(frozen=True)

    run_id: str
    status: RunStatus
    pending_reviews: tuple[ReviewItem, ...] = ()
    audit: AuditRecord | None = None
    error: str | None = None


class ValidationRequest(BaseModel):
    """Run the core Phase-5 validation rules over a set of settled field values."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    schema_: FieldSchema = Field(alias="schema")
    values: dict[str, str | None]
    ruleset: RuleSetSpec = Field(default_factory=RuleSetSpec)


class ValidationResponse(BaseModel):
    """Result of validation: ``ok`` plus the violation messages, if any."""

    model_config = ConfigDict(frozen=True)

    ok: bool
    issues: tuple[str, ...] = ()
