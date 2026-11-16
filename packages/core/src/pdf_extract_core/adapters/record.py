"""The record store adapter interface.

Persists documents and their audit records (which carry the field decisions, votes,
judge results and gate decisions). An in-memory and a SQLite adapter ship first;
Postgres arrives in Phase 7. All methods are async because persistence is I/O.
"""

from typing import Protocol, runtime_checkable

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.document import Document


@runtime_checkable
class RecordStore(Protocol):
    """Durable storage for documents and their audit trail."""

    async def save_document(self, document: Document) -> None:
        """Persist a document (upsert by its content-hash id)."""
        ...

    async def get_document(self, document_id: str) -> Document | None:
        """Return the stored document, or ``None`` if unknown."""
        ...

    async def save_audit_record(self, record: AuditRecord) -> None:
        """Persist a document's audit record (upsert by document id)."""
        ...

    async def get_audit_record(self, document_id: str) -> AuditRecord | None:
        """Return the stored audit record, or ``None`` if unknown."""
        ...
