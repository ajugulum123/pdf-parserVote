"""Supabase storage and retrieval adapters for pdf-extract.

Public surface: the blob store (Supabase Storage), the record store (Postgres), the
pgvector chunk store, the retrieval router, the layout chunker, the migration runner, and
the domain types these use. Everything is bound to one ``client_id`` for row-level
security; the core imports no vendor SDK and neither does the retrieval path.
"""

from pdf_extract_storage_supabase.chunking import chunk_document
from pdf_extract_storage_supabase.chunks import ChunkStore, vector_literal
from pdf_extract_storage_supabase.db import Database
from pdf_extract_storage_supabase.env import (
    StorageConfig,
    load_db_url,
    load_storage_config,
)
from pdf_extract_storage_supabase.interface import EmbeddingLabel, QueryEmbedder
from pdf_extract_storage_supabase.migrations import apply_migrations, migration_files
from pdf_extract_storage_supabase.models import (
    ChunkInput,
    ChunkMatch,
    ExtractedSummary,
    QuestionKind,
    RetrievalAnswer,
    SourceEmail,
    StructuredRow,
)
from pdf_extract_storage_supabase.record import PostgresRecordStore
from pdf_extract_storage_supabase.retrieval import RetrievalRouter, classify_question
from pdf_extract_storage_supabase.storage import SupabaseBlobStore, blob_key

__version__ = "0.1.0"

__all__ = [
    "ChunkInput",
    "ChunkMatch",
    "ChunkStore",
    "Database",
    "EmbeddingLabel",
    "ExtractedSummary",
    "PostgresRecordStore",
    "QueryEmbedder",
    "QuestionKind",
    "RetrievalAnswer",
    "RetrievalRouter",
    "SourceEmail",
    "StorageConfig",
    "StructuredRow",
    "SupabaseBlobStore",
    "__version__",
    "apply_migrations",
    "blob_key",
    "chunk_document",
    "classify_question",
    "load_db_url",
    "load_storage_config",
    "migration_files",
    "vector_literal",
]
