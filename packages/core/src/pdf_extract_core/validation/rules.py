"""Validation rules run after voting, configurable per document type.

A rule checks the document's settled field values (``{field_name: final_value}``) and the
schema, returning a :class:`Violation` when it fails, with a human-readable message. Rules
are pure and side-effect-free, so each is exhaustively testable; applying a report to the
review queue is a separate concern (see :mod:`pdf_extract_core.validation.apply`).

Four rule kinds cover the plan's examples:

* :class:`RequiredField` — a field must have a non-empty value (field scope).
* :class:`Pattern` — a present value must match a regex, e.g. an ID format (field scope).
* :class:`DateOrder` — one date field must not come after another (document scope).
* :class:`SumEquals` — part fields must sum to a total within a tolerance (document scope).

Values are parsed with the shared :func:`~pdf_extract_core.normalize.normalize` so a rule
compares canonical forms (``"$1,250.00"`` → ``"1250"``, ``"15 Jan 2026"`` → ``"2026-01-15"``).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType, Normalization
from pdf_extract_core.normalize import normalize

# Synthetic specs used only to reuse the shared normalizers for parsing rule operands.
_NUMBER_SPEC = FieldSpec(name="_n", type=FieldType.NUMBER, normalization=Normalization.NUMBER)
_DATE_SPEC = FieldSpec(name="_d", type=FieldType.DATE, normalization=Normalization.ISO_DATE)
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

Values = Mapping[str, str | None]


class RuleScope(StrEnum):
    """Whether a failed rule sends one field or the whole document to review."""

    FIELD = "field"
    DOCUMENT = "document"


class Violation(BaseModel):
    """One failed rule: the message shown to the reviewer and the fields involved."""

    model_config = ConfigDict(frozen=True)

    rule: str
    message: str
    scope: RuleScope
    fields: tuple[str, ...]


class ValidationReport(BaseModel):
    """The violations from running a rule set over one document."""

    model_config = ConfigDict(frozen=True)

    violations: tuple[Violation, ...] = ()

    @property
    def ok(self) -> bool:
        return not self.violations


@runtime_checkable
class ValidationRule(Protocol):
    """A pure check over settled field values and the schema."""

    @property
    def name(self) -> str: ...

    def check(self, values: Values, schema: FieldSchema) -> Violation | None: ...


def _present(values: Values, field: str) -> str | None:
    value = values.get(field)
    if value is None:
        return None
    text = value.strip()
    return text or None


def _as_decimal(values: Values, field: str) -> Decimal | None:
    raw = _present(values, field)
    if raw is None:
        return None
    try:
        return Decimal(normalize(raw, _NUMBER_SPEC))
    except InvalidOperation:
        return None


def _as_iso_date(values: Values, field: str) -> str | None:
    raw = _present(values, field)
    if raw is None:
        return None
    iso = normalize(raw, _DATE_SPEC)
    return iso if _ISO_DATE.fullmatch(iso) else None


class RequiredField(BaseModel):
    """The named field must carry a non-empty final value."""

    model_config = ConfigDict(frozen=True)

    field: str
    message: str = ""

    @property
    def name(self) -> str:
        return f"required:{self.field}"

    def check(self, values: Values, schema: FieldSchema) -> Violation | None:
        if _present(values, self.field) is not None:
            return None
        message = self.message or f"required field '{self.field}' is missing"
        return Violation(
            rule=self.name, message=message, scope=RuleScope.FIELD, fields=(self.field,)
        )


class Pattern(BaseModel):
    """A present value for ``field`` must fully match ``pattern`` (e.g. an ID format)."""

    model_config = ConfigDict(frozen=True)

    field: str
    pattern: str
    message: str = ""

    @property
    def name(self) -> str:
        return f"pattern:{self.field}"

    def check(self, values: Values, schema: FieldSchema) -> Violation | None:
        value = _present(values, self.field)
        if value is None or re.fullmatch(self.pattern, value) is not None:
            return None
        message = self.message or f"field '{self.field}' does not match {self.pattern!r}"
        return Violation(
            rule=self.name, message=message, scope=RuleScope.FIELD, fields=(self.field,)
        )


class DateOrder(BaseModel):
    """``earlier`` must not fall after ``later`` when both dates are present."""

    model_config = ConfigDict(frozen=True)

    earlier: str
    later: str
    message: str = ""

    @property
    def name(self) -> str:
        return f"date_order:{self.earlier}<={self.later}"

    def check(self, values: Values, schema: FieldSchema) -> Violation | None:
        a = _as_iso_date(values, self.earlier)
        b = _as_iso_date(values, self.later)
        if a is None or b is None or a <= b:  # ISO dates sort lexicographically
            return None
        message = self.message or f"'{self.earlier}' ({a}) is after '{self.later}' ({b})"
        return Violation(
            rule=self.name,
            message=message,
            scope=RuleScope.DOCUMENT,
            fields=(self.earlier, self.later),
        )


class SumEquals(BaseModel):
    """The ``parts`` fields must sum to ``total`` within ``tolerance`` when all present."""

    model_config = ConfigDict(frozen=True)

    total: str
    parts: tuple[str, ...] = Field(min_length=1)
    tolerance: Decimal = Decimal("0.01")
    message: str = ""

    @property
    def name(self) -> str:
        return f"sum:{'+'.join(self.parts)}={self.total}"

    def check(self, values: Values, schema: FieldSchema) -> Violation | None:
        total = _as_decimal(values, self.total)
        parts = [_as_decimal(values, part) for part in self.parts]
        if total is None or any(part is None for part in parts):
            return None
        summed = sum((part for part in parts if part is not None), Decimal("0"))
        if abs(summed - total) <= self.tolerance:
            return None
        message = self.message or (f"line items sum to {summed} but '{self.total}' is {total}")
        return Violation(
            rule=self.name,
            message=message,
            scope=RuleScope.DOCUMENT,
            fields=(self.total, *self.parts),
        )


@dataclass(frozen=True)
class ValidationRuleSet:
    """Validation rules keyed by document type (configurable per type)."""

    by_doc_type: dict[str, tuple[ValidationRule, ...]] = field(default_factory=dict)

    def rules_for(self, doc_type: str) -> tuple[ValidationRule, ...]:
        return self.by_doc_type.get(doc_type, ())


def validate(
    doc_type: str, values: Values, schema: FieldSchema, ruleset: ValidationRuleSet
) -> ValidationReport:
    """Run every rule configured for ``doc_type`` and collect the violations."""
    violations = tuple(
        violation
        for rule in ruleset.rules_for(doc_type)
        if (violation := rule.check(values, schema)) is not None
    )
    return ValidationReport(violations=violations)
