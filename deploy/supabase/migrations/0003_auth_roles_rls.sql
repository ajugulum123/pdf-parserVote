-- pdf-extract Phase 9: authentication binding, application roles, and data-access audit.
--
-- Applies AFTER the storage-supabase schema migrations (0001_init.sql, 0002_app_role.sql).
-- It adds the hosted-deployment access controls on top of the client-isolation RLS that
-- 0001 already enforces:
--
--   1. A token -> client binding so RLS applies from the user's JWT, not only from an
--      app-set GUC. On Supabase, `request.jwt.claims` carries the authenticated user's
--      claims; app.client_id() reads the `client_id` claim, falling back to the
--      `app.current_client_id` GUC that self-hosted / worker sessions set explicitly
--      (see storage-supabase/db.py). The existing 0001 policies keep working unchanged;
--      this function is the hosted path's source of truth and is also used by the audit.
--   2. The four application roles (client_viewer, client_admin, reviewer, operator) as a
--      claim read from the token, with a helper to test them in policies.
--   3. A data-access audit log: every write to a client-data table is recorded with the
--      client, table, operation, DB role and JWT subject. (SELECT reads are captured by
--      the platform's query logs / pgaudit, which cannot be triggered in-database; see
--      deploy/SECURITY.md.)
--
-- All settings are read with the `missing_ok => true` form so the migration applies
-- cleanly to a plain Postgres (local pgvector container) where no JWT GUC is set.

CREATE SCHEMA IF NOT EXISTS app;

-- --------------------------------------------------------------------------- --
-- 1. Identity helpers: client id and role from the JWT, GUC fallback.
-- --------------------------------------------------------------------------- --
CREATE OR REPLACE FUNCTION app.jwt_claims() RETURNS jsonb
    LANGUAGE sql STABLE AS $$
    SELECT COALESCE(
        NULLIF(current_setting('request.jwt.claims', true), '')::jsonb,
        '{}'::jsonb
    );
$$;

-- The client id that RLS binds to: the JWT `client_id` claim, else the explicit GUC the
-- worker/self-hosted path sets per transaction (storage-supabase db.py). NULL when unset,
-- so an unbound session matches no client rows.
CREATE OR REPLACE FUNCTION app.client_id() RETURNS text
    LANGUAGE sql STABLE AS $$
    SELECT COALESCE(
        NULLIF(app.jwt_claims() ->> 'client_id', ''),
        NULLIF(current_setting('app.current_client_id', true), '')
    );
$$;

-- The caller's application role: `role` claim from the JWT, else the `app.current_role`
-- GUC (self-hosted). One of client_viewer / client_admin / reviewer / operator, or NULL.
CREATE OR REPLACE FUNCTION app.current_app_role() RETURNS text
    LANGUAGE sql STABLE AS $$
    SELECT COALESCE(
        NULLIF(app.jwt_claims() ->> 'app_role', ''),
        NULLIF(current_setting('app.current_role', true), '')
    );
$$;

CREATE OR REPLACE FUNCTION app.has_role(VARIADIC roles text[]) RETURNS boolean
    LANGUAGE sql STABLE AS $$
    SELECT app.current_app_role() = ANY(roles);
$$;

-- --------------------------------------------------------------------------- --
-- 2. Data-access audit log. Client-scoped and RLS-isolated like every other table,
--    so a client viewer can only ever see their own access trail.
-- --------------------------------------------------------------------------- --
CREATE TABLE IF NOT EXISTS access_audit (
    id          bigserial PRIMARY KEY,
    client_id   text NOT NULL,
    table_name  text NOT NULL,
    operation   text NOT NULL,          -- INSERT / UPDATE / DELETE
    row_pk      text,                   -- document_id when the row carries one
    db_role     text NOT NULL,          -- the Postgres role that performed the write
    jwt_subject text,                   -- the authenticated user (JWT `sub`), when present
    app_role    text,                   -- the application role from the token
    at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS access_audit_client ON access_audit (client_id, at);

ALTER TABLE access_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE access_audit FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS access_audit_client_isolation ON access_audit;
CREATE POLICY access_audit_client_isolation ON access_audit
    USING (client_id = app.client_id())
    WITH CHECK (client_id = app.client_id());

-- The trigger that records one audit row per write. It derives the client from the
-- affected row (every client-data table has a client_id column) and the identity from
-- the current DB role and JWT claims.
CREATE OR REPLACE FUNCTION app.record_access() RETURNS trigger
    LANGUAGE plpgsql AS $$
DECLARE
    affected record;
    pk text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        affected := OLD;
    ELSE
        affected := NEW;
    END IF;
    BEGIN
        pk := affected.document_id;
    EXCEPTION WHEN undefined_column THEN
        pk := NULL;
    END;
    INSERT INTO access_audit (
        client_id, table_name, operation, row_pk, db_role, jwt_subject, app_role
    )
    VALUES (
        affected.client_id,
        TG_TABLE_NAME,
        TG_OP,
        pk,
        current_user,
        NULLIF(app.jwt_claims() ->> 'sub', ''),
        app.current_app_role()
    );
    RETURN affected;
END;
$$;

-- Attach the write-audit trigger to every client-data table from 0001.
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'documents', 'audit_records', 'gate_decisions', 'field_decisions',
        'votes', 'judge_results', 'human_corrections', 'call_usages', 'chunks'
    ]
    LOOP
        EXECUTE format('DROP TRIGGER IF EXISTS %I ON %I', 'audit_' || t, t);
        EXECUTE format(
            'CREATE TRIGGER %I AFTER INSERT OR UPDATE OR DELETE ON %I '
            'FOR EACH ROW EXECUTE FUNCTION app.record_access()',
            'audit_' || t, t
        );
    END LOOP;
END $$;

-- --------------------------------------------------------------------------- --
-- 3. Least-privilege grants. The app connects as a non-superuser role (0002's
--    pdf_extract_app, or Supabase's `authenticated`). Grant it the audit schema and
--    table; it may INSERT audit rows (via the trigger) and SELECT its own, never UPDATE
--    or DELETE them — the trail is append-only to the application.
-- --------------------------------------------------------------------------- --
DO $$
DECLARE
    app_role text;
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        app_role := 'authenticated';
    ELSIF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pdf_extract_app') THEN
        app_role := 'pdf_extract_app';
    ELSE
        app_role := NULL;
    END IF;

    IF app_role IS NOT NULL THEN
        EXECUTE format('GRANT USAGE ON SCHEMA app TO %I', app_role);
        EXECUTE format('GRANT SELECT, INSERT ON access_audit TO %I', app_role);
        EXECUTE format('GRANT USAGE, SELECT ON SEQUENCE access_audit_id_seq TO %I', app_role);
    END IF;
END $$;
