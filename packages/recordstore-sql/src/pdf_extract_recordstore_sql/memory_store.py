"""An in-process :class:`~pdf_extract_core.adapters.record.RecordStore`.

Dict-backed, with the same lossless JSON round-trip and the same field-decision query
API as the SQLite store, so code can use either interchangeably in tests and local runs.
"""

from __future__ import annotations

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import DecisionPath, FieldDecision
from pdf_extract_core.models.document import Document
from pdf_extract_recordstore_sql import _serde


class InMemoryRecordStore:
    """A :class:`RecordStore` backed by in-process dictionaries."""

    def __init__(self) -> None:
        self._documents: dict[str, str] = {}
        self._audits: dict[str, str] = {}
        self._index: list[_serde.FieldDecisionRow] = []

    async def save_document(self, document: Document) -> None:
        self._documents[document.document_id] = _serde.dump_document(document)

    async def get_document(self, document_id: str) -> Document | None:
        data = self._documents.get(document_id)
        return _serde.load_document(data) if data is not None else None

    async def save_audit_record(self, record: AuditRecord) -> None:
        self._audits[record.document_id] = _serde.dump_audit_record(record)
        self._index = [r for r in self._index if r.document_id != record.document_id]
        self._index.extend(_serde.index_rows(record))

    async def get_audit_record(self, document_id: str) -> AuditRecord | None:
        data = self._audits.get(document_id)
        return _serde.load_audit_record(data) if data is not None else None

    async def query_field_decisions(
        self,
        *,
        document_id: str | None = None,
        client_id: str | None = None,
        field_name: str | None = None,
        path: DecisionPath | None = None,
    ) -> list[FieldDecision]:
        """Return stored field decisions matching every supplied filter."""
        matched = [
            row
            for row in self._index
            if _serde.row_matches(
                row,
                document_id=document_id,
                client_id=client_id,
                field_name=field_name,
                path=path,
            )
        ]
        return _serde.rows_to_decisions(matched)
