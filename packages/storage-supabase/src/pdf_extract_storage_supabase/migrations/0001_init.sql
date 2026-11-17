-- pdf-extract Phase 7 schema: documents, the audit trail, and pgvector chunks.
-- Plain versioned SQL; the Supabase CLI (or the bundled runner) applies it as-is.
--
-- Row-level security is keyed on current_setting('app.current_client_id'), which the
-- app sets locally per transaction (see db.py). current_setting(..., true) returns NULL
-- when unset, so an unbound session sees no client rows at all.
--
-- The embedding column is vector(768): the default Gemini embedding dimension
-- (PDF_EXTRACT_EMBEDDING_DIM=768). Re-embedding at another dimension is a new migration
-- that alters the column and rebuilds the HNSW index.

CREATE EXTENSION IF NOT EXISTS vector;

-- --------------------------------------------------------------------------- --
-- documents: one row per PDF (content-hash id), plus denormalized business
-- columns (filled after extraction) and source-email provenance.
-- --------------------------------------------------------------------------- --
CREATE TABLE documents (
    document_id       text PRIMARY KEY,
    client_id         text NOT NULL,
    pdf_key           text,
    status            text NOT NULL DEFAULT 'pending',
    created_at        timestamptz NOT NULL,
    pages             jsonb NOT NULL DEFAULT '[]'::jsonb,
    -- denormalized, queryable extracted fields (structured-question SQL path)
    document_type     text,
    vendor            text,
    issue_date        date,
    due_date          date,
    total_amount      numeric,
    currency          text,
    -- source email provenance and auth-result verdicts
    source_sender     text,
    source_domain     text,
    source_message_id text,
    source_spf        text,
    source_dkim       text,
    source_dmarc      text,
    processed_at      timestamptz
);
CREATE INDEX documents_client ON documents (client_id);
CREATE INDEX documents_client_vendor ON documents (client_id, vendor);
CREATE INDEX documents_client_type ON documents (client_id, document_type);

-- --------------------------------------------------------------------------- --
-- audit_records: the per-document evidence-trail parent. Versions (Python, PDF
-- library, OCR engine, model/prompt) are structured metadata, held as JSONB.
-- --------------------------------------------------------------------------- --
CREATE TABLE audit_records (
    document_id text PRIMARY KEY REFERENCES documents (document_id) ON DELETE CASCADE,
    client_id   text NOT NULL,
    versions    jsonb NOT NULL,
    started_at  timestamptz NOT NULL,
    finished_at timestamptz NOT NULL
);

CREATE TABLE gate_decisions (
    id          bigserial PRIMARY KEY,
    document_id text NOT NULL REFERENCES documents (document_id) ON DELETE CASCADE,
    client_id   text NOT NULL,
    ordinal     integer NOT NULL,
    gate        text NOT NULL,
    outcome     text NOT NULL,
    reason      text NOT NULL,
    field_name  text,
    page_number integer,
    ts          timestamptz NOT NULL
);
CREATE INDEX gate_decisions_document ON gate_decisions (document_id);

CREATE TABLE field_decisions (
    id          bigserial PRIMARY KEY,
    document_id text NOT NULL REFERENCES documents (document_id) ON DELETE CASCADE,
    client_id   text NOT NULL,
    ordinal     integer NOT NULL,
    field_name  text NOT NULL,
    final_value text,
    path        text NOT NULL,
    grounding   jsonb NOT NULL,
    UNIQUE (document_id, field_name)
);
CREATE INDEX field_decisions_document ON field_decisions (document_id);

CREATE TABLE votes (
    id               bigserial PRIMARY KEY,
    document_id      text NOT NULL REFERENCES documents (document_id) ON DELETE CASCADE,
    client_id        text NOT NULL,
    field_name       text NOT NULL,
    ordinal          integer NOT NULL,
    source           text NOT NULL,
    abstained        boolean NOT NULL,
    raw_value        text,
    normalized_value text,
    abstain_reason   text,
    snippet          text,
    page_number      integer
);
CREATE INDEX votes_document_field ON votes (document_id, field_name);

CREATE TABLE judge_results (
    id           bigserial PRIMARY KEY,
    document_id  text NOT NULL REFERENCES documents (document_id) ON DELETE CASCADE,
    client_id    text NOT NULL,
    field_name   text NOT NULL,
    chosen_value text,
    snippet      text,
    page_number  integer,
    bbox         jsonb,
    reason       text NOT NULL DEFAULT '',
    UNIQUE (document_id, field_name)
);

CREATE TABLE human_corrections (
    id           bigserial PRIMARY KEY,
    document_id  text NOT NULL REFERENCES documents (document_id) ON DELETE CASCADE,
    client_id    text NOT NULL,
    field_name   text NOT NULL,
    item_id      text NOT NULL,
    reviewer_id  text NOT NULL,
    chosen_value text,
    decided_at   timestamptz NOT NULL,
    note         text NOT NULL DEFAULT '',
    UNIQUE (document_id, field_name)
);

CREATE TABLE call_usages (
    id             bigserial PRIMARY KEY,
    document_id    text NOT NULL REFERENCES documents (document_id) ON DELETE CASCADE,
    client_id      text NOT NULL,
    ordinal        integer NOT NULL,
    call_id        text NOT NULL,
    kind           text NOT NULL,
    source         text NOT NULL,
    model_name     text,
    prompt_version text,
    input_tokens   integer NOT NULL DEFAULT 0,
    output_tokens  integer NOT NULL DEFAULT 0,
    cached_tokens  integer NOT NULL DEFAULT 0,
    latency_ms     double precision NOT NULL DEFAULT 0,
    ts             timestamptz NOT NULL,
    cost           numeric,
    price_as_of    text
);
CREATE INDEX call_usages_document ON call_usages (document_id);

-- --------------------------------------------------------------------------- --
-- chunks: layout chunks with their embedding vector, for RAG retrieval.
-- --------------------------------------------------------------------------- --
CREATE TABLE chunks (
    chunk_id          text PRIMARY KEY,
    client_id         text NOT NULL,
    document_id       text NOT NULL REFERENCES documents (document_id) ON DELETE CASCADE,
    page_number       integer NOT NULL,
    bbox              jsonb,
    text              text NOT NULL,
    embedding         vector(768) NOT NULL,
    embedding_model   text NOT NULL,
    embedding_version text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chunks_client_document ON chunks (client_id, document_id);
CREATE INDEX chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);

-- --------------------------------------------------------------------------- --
-- Row-level security: every client-data table is isolated by client_id. FORCE
-- so even the table owner is subject; only a superuser / BYPASSRLS role escapes,
-- and the app never connects as one.
-- --------------------------------------------------------------------------- --
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'documents', 'audit_records', 'gate_decisions', 'field_decisions',
        'votes', 'judge_results', 'human_corrections', 'call_usages', 'chunks'
    ]
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format(
            'CREATE POLICY %I ON %I '
            'USING (client_id = current_setting(''app.current_client_id'', true)) '
            'WITH CHECK (client_id = current_setting(''app.current_client_id'', true))',
            t || '_client_isolation', t
        );
    END LOOP;
END $$;
