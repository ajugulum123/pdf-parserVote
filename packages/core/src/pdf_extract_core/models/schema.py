"""User-defined extraction schema for a document type.

A :class:`FieldSchema` is the per-document-type contract the whole pipeline extracts
against: an ordered list of :class:`FieldSpec`, each naming a field, its type, a
human-readable description, the normalization rule to canonicalize its value before
comparison, and whether it is ``critical`` (amounts, IDs, dates, party names) and so
subject to the stricter acceptance rules in the voting gate.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class FieldType(StrEnum):
    """The value type a field carries."""

    STRING = "string"
    NUMBER = "number"
    INTEGER = "integer"
    DATE = "date"
    BOOLEAN = "boolean"
    CURRENCY = "currency"


class Normalization(StrEnum):
    """Named rule for canonicalizing a raw value before values are compared.

    The rules themselves are implemented in the voting gate (Phase 3); here each field
    only declares which one applies.
    """

    NONE = "none"
    TRIM_CASEFOLD = "trim_casefold"
    ISO_DATE = "iso_date"
    NUMBER = "number"
    CURRENCY = "currency"


class FieldSpec(BaseModel):
    """One field in a document type's schema."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    type: FieldType
    description: str = ""
    normalization: Normalization = Normalization.NONE
    critical: bool = False


class FieldSchema(BaseModel):
    """An ordered set of fields extracted from one document type."""

    model_config = ConfigDict(frozen=True)

    doc_type: str = Field(min_length=1)
    version: str = "1"
    fields: tuple[FieldSpec, ...]

    @model_validator(mode="after")
    def _check_unique_names(self) -> "FieldSchema":
        names = [f.name for f in self.fields]
        if len(names) != len(set(names)):
            raise ValueError("field names within a schema must be unique")
        if not names:
            raise ValueError("a schema must define at least one field")
        return self

    @property
    def field_names(self) -> tuple[str, ...]:
        return tuple(f.name for f in self.fields)

    def field(self, name: str) -> FieldSpec:
        for spec in self.fields:
            if spec.name == name:
                return spec
        raise KeyError(name)
