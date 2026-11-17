# pdf-extract — staging deploy runbook (Supabase + Vercel)

One command deploys the pipeline to staging. The live run needs the captain's Supabase and
Vercel logins; nothing here was run against a remote (see `SECURITY.md` §8).

## 0. Prerequisites (captain, one-time)

- A Supabase project for staging (its **project ref** and the **non-superuser** DB
  connection string — Supabase `authenticated`/pooled, so RLS is enforced).
- A Vercel project linked to the `packages/service-api` directory.
- Node/`npx` available (the script runs the pinned Supabase and Vercel CLIs via `npx`;
  nothing is installed globally). `psql` for the one explicit migration step.

## 1. Set credentials (shell session only — never commit)

```
export SUPABASE_PROJECT_REF=<staging-project-ref>
export SUPABASE_ACCESS_TOKEN=<supabase personal/CI token>   # for `supabase link`
export SUPABASE_DB_URL=<non-superuser pooled postgres URL>
export VERCEL_TOKEN=<vercel deploy token>
```

Then set the application env vars (names in `deploy/vercel/env.manifest.md`) on the Vercel
project as encrypted variables, and register the SSO IdP on the Supabase project so tokens
carry `client_id` and `app_role` claims.

## 2. Dry run first (no credentials needed, makes no remote call)

```
deploy/scripts/stage.sh
```

Validates `vercel.json`, `config.toml` and the migration set, and prints every step it
would take. Safe to run anytime.

## 3. Deploy to staging

```
deploy/scripts/stage.sh --deploy
```

Which runs, in order:
1. `supabase link` + `supabase db push` — applies `storage-supabase` `0001`→`0002`.
2. `psql ... 0003_auth_roles_rls.sql` — applies the Phase-9 auth/role/audit migration.
3. `vercel pull` + `vercel deploy` — deploys the core HTTP service (root
   `packages/service-api`, entry `api/index.py`, dependencies from that package's
   `requirements.txt`) with `deploy/vercel/vercel.json`.

The script **refuses to deploy** unless `--deploy` is passed and all three of
`VERCEL_TOKEN`, `SUPABASE_DB_URL`, `SUPABASE_PROJECT_REF` are set.

## 4. End-to-end smoke check (the Phase-9 "runs the pipeline end to end" gate)

After deploy, POST a fixture PDF to the service and assert a complete `AuditRecord` comes
back (every gate decision, votes, grounding, cost). Confirm one client's token cannot read
another client's rows (RLS), and that the write landed a row in `access_audit`.

## 5. Rollback

- Service: `vercel rollback <previous-deployment-url> --token $VERCEL_TOKEN`.
- Schema: migrations are forward-only; keep a point-in-time restore / snapshot before
  `--deploy`. `0003` objects can be dropped (`DROP TRIGGER audit_* ...; DROP TABLE
  access_audit; DROP SCHEMA app CASCADE;`) if a full revert is required.

## 6. Secret rotation

Rotate `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_DB_URL` credentials and the provider API
keys on a schedule and on any staff change: update the value in the Vercel/Supabase secret
store and redeploy — no code change. The SSO client secret rotates in the IdP + Supabase
Auth config.

## 7. Bring your own account (client-owned Supabase + Vercel)

Same steps, pointed at the **client's** Supabase project and Vercel team: set their
`SUPABASE_PROJECT_REF` / `SUPABASE_DB_URL` / `VERCEL_TOKEN`, register their SSO IdP, and
run `stage.sh --deploy`. No repo change is needed — no project ids or secrets are
committed. Data, blobs and audit stay entirely in the client's tenant and region.
