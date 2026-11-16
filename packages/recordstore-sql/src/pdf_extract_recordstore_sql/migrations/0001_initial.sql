-- RecordStore schema, version 1.
--
-- Laid out so the Phase 7 Supabase/Postgres schema can mirror it directly: every table
-- carries client_id (ready for row-level security), timestamps are ISO-8601 TEXT, and
-- the domain payloads are stored as lossless JSON TEXT. The documents/audit_records
-- tables round-trip whole Document/AuditRecord objects; field_decisions is a queryable
-- index over the audit trail (by document, field and decision path).

CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    client_id   TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    document    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_client ON documents (client_id);

CREATE TABLE IF NOT EXISTS audit_records (
    document_id TEXT PRIMARY KEY,
    client_id   TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    record      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_records_client ON audit_records (client_id);

CREATE TABLE IF NOT EXISTS field_decisions (
    document_id   TEXT NOT NULL,
    client_id     TEXT NOT NULL,
    field_name    TEXT NOT NULL,
    decision_path TEXT NOT NULL,
    final_value   TEXT,
    decision      TEXT NOT NULL,
    PRIMARY KEY (document_id, field_name),
    FOREIGN KEY (document_id) REFERENCES audit_records (document_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_field_decisions_client ON field_decisions (client_id);
CREATE INDEX IF NOT EXISTS idx_field_decisions_field ON field_decisions (field_name);
CREATE INDEX IF NOT EXISTS idx_field_decisions_path ON field_decisions (decision_path);
