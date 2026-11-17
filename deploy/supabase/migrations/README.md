# Supabase migrations — apply order

The canonical schema migrations live with the adapter that owns them,
`packages/storage-supabase/src/pdf_extract_storage_supabase/migrations/`, so the code and
its schema stay versioned together. Deployment applies them **in this order**, then adds
the Phase-9 access-control migration here:

1. `storage-supabase/0001_init.sql` — documents, audit trail, pgvector chunks, and the
   per-client RLS policies (keyed on `app.current_client_id`).
2. `storage-supabase/0002_app_role.sql` — the non-superuser `pdf_extract_app` role for
   self-hosted / local Postgres. **Skip on Supabase**, which ships the `authenticated`
   role instead (0003 grants to whichever exists).
3. `deploy/supabase/migrations/0003_auth_roles_rls.sql` — JWT → client/role binding
   (`app.client_id()`, `app.current_app_role()`), the four application roles, and the
   append-only `access_audit` write-audit log with its triggers.

`deploy/scripts/stage.sh` applies all three with the `apply_migrations` runner from the
storage-supabase package (see that package's `migrations.py`), or with
`supabase db push` when deploying through the Supabase CLI.

Why 0003 lives here and not in the package: it is a *deployment* concern (hosted auth,
audit) rather than part of the open-source storage adapter's own schema. Keeping it under
`deploy/supabase` keeps the adapter package portable.
