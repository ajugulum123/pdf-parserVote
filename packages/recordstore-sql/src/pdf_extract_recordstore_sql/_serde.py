"""Lossless (de)serialization and the audit-trail query helpers.

Documents and audit records are stored as Pydantic v2 JSON, which restores every value
exactly — ``Decimal`` costs, timezone-aware datetimes and the nested tuples all come back
unchanged. Both the in-memory and SQLite stores share these helpers so their querying and
round-trip behaviour stay identical.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import DecisionPath, FieldDecision
from pdf_extract_core.models.document import Document


def dump_document(document: Document) -> str:
    return document.model_dump_json()


def load_document(data: str) -> Document:
    return Document.model_validate_json(data)


def dump_audit_record(record: AuditRecord) -> str:
    return record.model_dump_json()


def load_audit_record(data: str) -> AuditRecord:
    return AuditRecord.model_validate_json(data)


def load_field_decision(data: str) -> FieldDecision:
    return FieldDecision.model_validate_json(data)


@dataclass(frozen=True)
class FieldDecisionRow:
    """One index row for the ``field_decisions`` table / in-memory index."""

    document_id: str
    client_id: str
    field_name: str
    decision_path: str
    final_value: str | None
    decision_json: str


def index_rows(record: AuditRecord) -> list[FieldDecisionRow]:
    """Flatten an audit record's field decisions into queryable index rows."""
    return [
        FieldDecisionRow(
            document_id=record.document_id,
            client_id=record.client_id,
            field_name=decision.field_name,
            decision_path=decision.path.value,
            final_value=decision.final_value,
            decision_json=decision.model_dump_json(),
        )
        for decision in record.field_decisions
    ]


def row_matches(
    row: FieldDecisionRow,
    *,
    document_id: str | None,
    client_id: str | None,
    field_name: str | None,
    path: DecisionPath | None,
) -> bool:
    """Whether an index row satisfies the given optional filters."""
    if document_id is not None and row.document_id != document_id:
        return False
    if client_id is not None and row.client_id != client_id:
        return False
    if field_name is not None and row.field_name != field_name:
        return False
    return not (path is not None and row.decision_path != path.value)


def rows_to_decisions(rows: Iterable[FieldDecisionRow]) -> list[FieldDecision]:
    """Reconstruct the stored :class:`FieldDecision`s from index rows."""
    return [load_field_decision(row.decision_json) for row in rows]
