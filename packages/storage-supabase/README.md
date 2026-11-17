# pdf-extract-storage-supabase

Supabase storage and retrieval for pdf-extract. Replaces the Google Cloud placeholder:
Supabase Storage for blobs, Supabase Postgres (pgvector) for records and chunks, with
row-level security isolating every client.

## What it provides

- **`SupabaseBlobStore`** — `BlobStore` over Supabase Storage. Originals are keyed by
  content hash (free dedupe) under a per-client prefix (`blob_key`).
- **`PostgresRecordStore`** — `RecordStore` over Postgres. Documents and the full audit
  trail (gate decisions, field decisions, votes, judge results, human corrections, call
  usages) persist into normalized tables and reconstruct faithfully.
- **`ChunkStore`** — layout chunks with pgvector embeddings and an HNSW index; similarity
  search filters by client, document type, vendor and date *before* ranking.
- **`RetrievalRouter`** — classifies a question (structured / unstructured / mixed) and
  routes it to SQL over extracted fields and/or RAG over chunks. Every path is client-bound.
- **`chunk_document`** — layout chunker (by page or section, tables kept whole).
- **`apply_migrations`** — runs the plain versioned SQL in `migrations/`.

## Client isolation (RLS)

Every client-data table has a policy keyed on `current_setting('app.current_client_id')`.
Each store is constructed with a `client_id`; every statement runs in a transaction that
sets that GUC locally, so the connection only ever sees one client's rows. Run the app as
a **non-superuser** role (`pdf_extract_app` in `0002_app_role.sql`, or Supabase's
`authenticated`) — a superuser bypasses RLS.

## What it needs

| Variable | Meaning |
| --- | --- |
| `SUPABASE_URL` | Supabase project base URL (Storage REST) |
| `SUPABASE_SERVICE_ROLE_KEY` | secret; sent only as request headers, never logged |
| `SUPABASE_DB_URL` | Postgres connection URL (asyncpg) — a secret |
| `PDF_EXTRACT_STORAGE_BUCKET` | Storage bucket name |

The `chunks.embedding` column is `vector(768)` (the default Gemini embedding dimension,
`PDF_EXTRACT_EMBEDDING_DIM=768`). Re-embedding at another dimension is a new migration.

## Tests

Postgres tests spin up `pgvector/pgvector:pg16` in Docker, apply the migrations, and run
the store/retrieval/RLS suites as the non-superuser app role; they **skip cleanly** when
Docker is unavailable. Storage tests use an httpx mock transport — no live HTTP. Run from
the repo root with `uv run pytest packages/storage-supabase`.
