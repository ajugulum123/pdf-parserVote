# deploy

Infrastructure configuration for pdf-extract on **Supabase** (Postgres + pgvector +
Storage + Auth with RLS) and **Vercel** (the core HTTP service) — the lightweight hosting
that replaces the original Google Cloud design (Cloud Run / Cloud SQL / GCS / Vertex AI).
Secrets never live in the repository.

## Layout

- `vercel/` — the core HTTP service deployment config (`vercel.json`, `.vercelignore`,
  env manifest). The service itself lives at `packages/service-api`, whose
  `api/index.py` is the Vercel Python Function entry; see `vercel/README.md`.
- `supabase/` — `config.toml` and the Phase-9 migration `0003_auth_roles_rls.sql` (JWT →
  client/role binding, the four app roles, and the `access_audit` log). The base schema
  migrations stay in `packages/storage-supabase`; `supabase/migrations/README.md` gives
  the full apply order.
- `scripts/stage.sh` — one-command staging deploy (dry-run by default; refuses to deploy
  without `--deploy` and credentials).
- `SECURITY.md` — the Phase-9 security checklist covering deployment modes, SSO+MFA,
  client-id-in-token → RLS, roles, least-privilege identities, secrets + rotation, and
  data-access audit logs. **Start here.**
- `RUNBOOK.md` — step-by-step staging deploy, rollback, rotation, and the bring-your-own
  account path.

## Deployment modes (detail in `SECURITY.md` §1)

Default (commercial models, local OCR/parser/grounding) · self-hosted (open-weight models
via `packages/llm-openai-compatible`) · hybrid (local voters, commercial judge on cropped
regions only) · bring-your-own-account (client's own Supabase + Vercel).

## Status

Config validates offline (see the Phase-9 proof log). **The live staging deploy is waiting
on captain Supabase + Vercel credentials** — `stage.sh` + `RUNBOOK.md` are ready; no login
or deploy was attempted.
