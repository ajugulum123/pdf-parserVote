"""In-memory and SQLite RecordStore adapters for pdf-extract.

Both implement :class:`pdf_extract_core.adapters.record.RecordStore`, round-trip audit
records losslessly as JSON, and expose ``query_field_decisions`` for querying the audit
trail by document, field and decision path. Postgres (Supabase) arrives in Phase 7.
"""

from pdf_extract_recordstore_sql.memory_store import InMemoryRecordStore
from pdf_extract_recordstore_sql.sqlite_store import ENV_SQLITE_PATH, SqliteRecordStore

__version__ = "0.0.0"

__all__ = [
    "ENV_SQLITE_PATH",
    "InMemoryRecordStore",
    "SqliteRecordStore",
    "__version__",
]
