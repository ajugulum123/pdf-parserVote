"""The validation rules: each kind passes on good input and fails with a message."""

from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType
from pdf_extract_core.validation.rules import (
    DateOrder,
    Pattern,
    RequiredField,
    RuleScope,
    SumEquals,
    ValidationRuleSet,
    validate,
)


def _schema() -> FieldSchema:
    return FieldSchema(
        doc_type="invoice",
        fields=(
            FieldSpec(name="invoice_number", type=FieldType.STRING, critical=True),
            FieldSpec(name="subtotal", type=FieldType.CURRENCY),
            FieldSpec(name="tax", type=FieldType.CURRENCY),
            FieldSpec(name="total", type=FieldType.CURRENCY),
            FieldSpec(name="issued", type=FieldType.DATE),
            FieldSpec(name="due", type=FieldType.DATE),
        ),
    )


def test_required_field_fails_when_missing_or_blank() -> None:
    rule = RequiredField(field="invoice_number")
    assert rule.check({"invoice_number": "INV-1"}, _schema()) is None
    violation = rule.check({"invoice_number": None}, _schema())
    assert violation is not None
    assert violation.scope is RuleScope.FIELD
    assert violation.fields == ("invoice_number",)
    assert rule.check({"invoice_number": "   "}, _schema()) is not None


def test_pattern_only_checks_present_values() -> None:
    rule = Pattern(field="invoice_number", pattern=r"INV-\d+", message="bad id")
    assert rule.check({"invoice_number": "INV-42"}, _schema()) is None
    assert (
        rule.check({"invoice_number": None}, _schema()) is None
    )  # presence is RequiredField's job
    violation = rule.check({"invoice_number": "X-42"}, _schema())
    assert violation is not None
    assert violation.message == "bad id"


def test_sum_equals_within_tolerance() -> None:
    rule = SumEquals(total="total", parts=("subtotal", "tax"))
    ok = {"subtotal": "$100.00", "tax": "$5.00", "total": "105"}
    assert rule.check(ok, _schema()) is None
    bad = {"subtotal": "100", "tax": "5", "total": "200"}
    violation = rule.check(bad, _schema())
    assert violation is not None
    assert violation.scope is RuleScope.DOCUMENT
    assert set(violation.fields) == {"total", "subtotal", "tax"}


def test_sum_equals_skips_when_an_operand_is_missing() -> None:
    rule = SumEquals(total="total", parts=("subtotal", "tax"))
    assert rule.check({"subtotal": "100", "total": "105"}, _schema()) is None


def test_date_order_detects_reversed_dates() -> None:
    rule = DateOrder(earlier="issued", later="due")
    assert rule.check({"issued": "2026-01-01", "due": "2026-02-01"}, _schema()) is None
    assert rule.check({"issued": "2026-01-01", "due": "2026-01-01"}, _schema()) is None
    violation = rule.check({"issued": "2026-02-01", "due": "2026-01-01"}, _schema())
    assert violation is not None
    assert violation.scope is RuleScope.DOCUMENT


def test_date_order_normalizes_mixed_formats() -> None:
    rule = DateOrder(earlier="issued", later="due")
    # "15 Jan 2026" vs ISO "2026-01-10": issued is after due → violation.
    assert rule.check({"issued": "15 Jan 2026", "due": "2026-01-10"}, _schema()) is not None


def test_validate_collects_all_violations_for_a_doc_type() -> None:
    ruleset = ValidationRuleSet(
        by_doc_type={
            "invoice": (
                RequiredField(field="invoice_number"),
                SumEquals(total="total", parts=("subtotal", "tax")),
            )
        }
    )
    values = {"invoice_number": None, "subtotal": "100", "tax": "5", "total": "200"}
    report = validate("invoice", values, _schema(), ruleset)
    assert not report.ok
    assert len(report.violations) == 2


def test_validate_with_no_rules_for_doc_type_is_ok() -> None:
    report = validate("receipt", {}, _schema(), ValidationRuleSet())
    assert report.ok
    assert report.violations == ()
