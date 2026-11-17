-- Application database role for self-hosted / local-Postgres deployments.
--
-- The app connects as this NON-superuser, NON-BYPASSRLS role so the row-level security
-- policies in 0001 are actually enforced. No password is set here (no secret in the
-- repo): grant it a login credential out of band (ALTER ROLE ... PASSWORD, or an IAM /
-- auth method). On Supabase the equivalent role is the built-in `authenticated` role, so
-- there this migration can be skipped and the GRANTs pointed at `authenticated` instead.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'pdf_extract_app') THEN
        CREATE ROLE pdf_extract_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO pdf_extract_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO pdf_extract_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO pdf_extract_app;
