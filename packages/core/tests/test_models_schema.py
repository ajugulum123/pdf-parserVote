import pytest
from pydantic import ValidationError

from pdf_extract_core.models.schema import (
    FieldSchema,
    FieldSpec,
    FieldType,
    Normalization,
)


def _spec(name: str, *, critical: bool = False) -> FieldSpec:
    return FieldSpec(name=name, type=FieldType.STRING, critical=critical)


def test_field_spec_defaults() -> None:
    spec = FieldSpec(name="x", type=FieldType.NUMBER)
    assert spec.description == ""
    assert spec.normalization is Normalization.NONE
    assert spec.critical is False


def test_field_spec_name_required_nonempty() -> None:
    with pytest.raises(ValidationError):
        FieldSpec(name="", type=FieldType.STRING)


def test_schema_field_names_preserve_order() -> None:
    schema = FieldSchema(doc_type="invoice", fields=(_spec("a"), _spec("b"), _spec("c")))
    assert schema.field_names == ("a", "b", "c")


def test_schema_lookup_by_name() -> None:
    critical = _spec("total", critical=True)
    schema = FieldSchema(doc_type="invoice", fields=(_spec("notes"), critical))
    assert schema.field("total") is critical
    with pytest.raises(KeyError):
        schema.field("missing")


def test_schema_rejects_duplicate_names() -> None:
    with pytest.raises(ValidationError):
        FieldSchema(doc_type="invoice", fields=(_spec("a"), _spec("a")))


def test_schema_requires_at_least_one_field() -> None:
    with pytest.raises(ValidationError):
        FieldSchema(doc_type="invoice", fields=())


def test_schema_default_version() -> None:
    schema = FieldSchema(doc_type="invoice", fields=(_spec("a"),))
    assert schema.version == "1"
