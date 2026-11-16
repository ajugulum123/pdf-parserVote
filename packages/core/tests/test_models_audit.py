from datetime import UTC, datetime
from decimal import Decimal

from pdf_extract_core.models.audit import (
    AuditRecord,
    CallKind,
    CallUsage,
)
from pdf_extract_core.testing import samples


def _usage(cost: Decimal | None) -> CallUsage:
    return CallUsage(
        call_id="c",
        kind=CallKind.LLM_EXTRACT,
        source="llm_a",
        input_tokens=1000,
        output_tokens=100,
        timestamp=datetime(2026, 1, 1, tzinfo=UTC),
        cost=cost,
    )


def test_call_usage_total_tokens() -> None:
    usage = _usage(None)
    assert usage.total_tokens == 1100
    assert usage.cached_tokens == 0


def test_audit_total_cost_sums_known_costs() -> None:
    record = samples.make_audit_record().model_copy(
        update={"usages": (_usage(Decimal("0.01")), _usage(Decimal("0.02")), _usage(None))}
    )
    assert record.total_cost == Decimal("0.03")


def test_audit_total_cost_none_when_all_unknown() -> None:
    record = samples.make_audit_record().model_copy(update={"usages": (_usage(None),)})
    assert record.total_cost is None


def test_audit_record_json_roundtrip() -> None:
    record = samples.make_audit_record()
    dumped = record.model_dump_json()
    restored = AuditRecord.model_validate_json(dumped)
    assert restored == record
    assert restored.versions.ocr_engine is not None
    assert restored.versions.ocr_engine.name == "tesseract"
    assert restored.field_decisions[0].field_name == "invoice_number"


def test_call_kind_values() -> None:
    assert {k.value for k in CallKind} == {"ocr", "llm_extract", "llm_judge"}


def test_version_info_carries_models() -> None:
    versions = samples.make_version_info()
    assert versions.python
    assert versions.pdf_library is not None
    assert versions.models[0].role == "llm_a"
