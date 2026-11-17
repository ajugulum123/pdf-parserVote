"""The typed hand-off from intake to the core.

Intake does not reimplement any pipeline logic. When a PDF is accepted it is handed to
the core through this one function: store the bytes in the ``BlobStore`` under a
content-addressed key and create the ``Document`` in the ``RecordStore``. Page
rendering, triage and extraction all happen later in the core pipeline, so the freshly
ingested document has no pages yet.
"""

from datetime import UTC, datetime

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.models.document import Document, document_id

_PDF_CONTENT_TYPE = "application/pdf"


def _hash_segment(doc_id: str) -> str:
    """The content-hash hex, without the ``sha256:`` prefix (a clean path segment)."""
    return doc_id.split(":", 1)[-1]


def original_pdf_key(client_id: str, doc_id: str) -> str:
    """The blob key for a document's original PDF: ``<client>/<hash>/original.pdf``."""
    return f"{client_id}/{_hash_segment(doc_id)}/original.pdf"


async def handoff_pdf(
    pdf_bytes: bytes,
    client_id: str,
    *,
    blob: BlobStore,
    record: RecordStore,
    created_at: datetime | None = None,
) -> Document:
    """Store an accepted PDF and create its ``Document``; return the document.

    Idempotent by content hash: re-handing the same bytes overwrites the same blob key
    and upserts the same document id.
    """
    doc_id = document_id(pdf_bytes)
    key = original_pdf_key(client_id, doc_id)
    await blob.put(key, pdf_bytes, _PDF_CONTENT_TYPE)
    document = Document(
        document_id=doc_id,
        client_id=client_id,
        pdf_key=key,
        pages=(),
        created_at=created_at or datetime.now(UTC),
    )
    await record.save_document(document)
    return document
