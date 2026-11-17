# pdf-extract — deployment security checklist (Phase 9)

Hosting: **Supabase** (Postgres + pgvector + Storage + Auth, with RLS) and **Vercel**
(the core HTTP service), replacing the original Google Cloud design. This checklist is the
Phase-9 "Done when" deliverable: it covers every data-control and authentication item in
the build plan's Phase 9, retargeted to Supabase + Vercel.

Status legend: **[config]** shipped as config/code in this repo · **[platform]** set in
the Supabase/Vercel dashboard or CLI at deploy time (runbook) · **[waiting]** needs captain
credentials for the live staging run.

## 1. Deployment options (data control)

| Option | How it is supported | Status |
| --- | --- | --- |
| **Default** — commercial models, OCR + parser + grounding run locally in the service | Voters/judge are Anthropic + Gemini adapters; triage, parsers and grounding are pure core Python that runs in-process in the Vercel function. Only the model calls leave the tenant. | [config] |
| **Self-hosted models** — open-weight models, nothing leaves the network | `packages/llm-openai-compatible` (`OpenAICompatibleLlmProvider`) points `llm_a`/`llm_b`/`judge` at a vLLM or Ollama endpoint via `PDF_EXTRACT_OPENAI_COMPAT_BASE_URL`. Set all three roles to it and no document text/image reaches a commercial API. | [config] |
| **Hybrid** — local voters, commercial judge sees only cropped regions | Voters use the OpenAI-compatible (or local) provider; the judge uses a commercial adapter. The judge is called in `pdf_extract_core.judge` with a **crop** of the escalated field's page region (`crop_page_image`), never the whole page/document — so only the minimal region of escalated fields leaves the network. | [config] |
| **Bring your own account** — client's own Supabase project + Vercel team | No project ids or secrets are committed; `config.toml`/`vercel.json` are parameterized and applied against the client's own project (see `RUNBOOK.md` → BYO section). Migrations and RLS apply identically there. | [config] |

## 2. Authentication & people access

| Requirement | How it is enforced | Status |
| --- | --- | --- |
| **SSO** for reviewers/admins | Supabase Auth SSO (SAML/OIDC), `enable_signup=false` so identities only come from the IdP (`config.toml` `[auth.sso]`). | [config]+[platform] |
| **MFA** required for reviewers/admins | `[auth.mfa]` TOTP enabled; enforced for `reviewer`/`client_admin`/`operator` at the app layer before internal tools load. | [config]+[platform] |
| **Internal tools (review UI) behind auth** (the GCP "Identity-Aware Proxy" role) | The review UI is a protected route: no anonymous access, SSO+MFA session required, served only to `reviewer`/`operator`/`client_admin`. Vercel deployment protection + app-layer auth stand in for IAP. | [config]+[platform] |

## 3. Authorization

| Requirement | How it is enforced | Status |
| --- | --- | --- |
| **Client id carried in the token, set on each DB session so RLS applies** | The JWT carries a `client_id` claim; `app.client_id()` (migration `0003`) reads it, and all 0001 RLS policies isolate every client-data table on it. The worker/self-hosted path sets the same value via the `app.current_client_id` GUC per transaction (`storage-supabase/db.py`). The app always connects as a **non-superuser** role so RLS is never bypassed. | [config] |
| **Roles: client viewer, client admin, reviewer, operator** | Carried as the JWT `app_role` claim; `app.current_app_role()` / `app.has_role(...)` (migration `0003`) expose it to policies and the app. Role→permission matrix below. | [config] |

Role → permission matrix (enforced at the API layer, with RLS as the hard client boundary):

| Role | Read own client's extracted data | Manage client config/users | Resolve review items | Cross-client / ops |
| --- | --- | --- | --- | --- |
| client_viewer | ✓ | ✗ | ✗ | ✗ |
| client_admin | ✓ | ✓ (own client) | ✗ | ✗ |
| reviewer | ✓ (fields under review) | ✗ | ✓ | ✗ |
| operator | — (no client data by default) | ✗ | ✗ | ✓ infra/ops, audited |

## 4. Service identities (least privilege, no long-lived keys)

| Requirement | How it is enforced | Status |
| --- | --- | --- |
| **One least-privilege identity per component** | The Vercel function runs as the project's managed identity; the DB connection uses the non-superuser `authenticated`/`pdf_extract_app` role with only `SELECT/INSERT/UPDATE/DELETE` on public tables (0002) and append-only access to `access_audit` (0003 — `SELECT, INSERT`, no `UPDATE/DELETE`). The Gmail intake worker (Phase 8) uses its own scoped identity. | [config]+[platform] |
| **No long-lived key files where the platform allows** | Vercel uses project-scoped env secrets + short-lived build tokens (no service-account key files). Supabase access is via the service-role key and DB URL held in the secret store, not key files on disk. Gmail's Google service account (unavoidable for domain-wide delegation) is the one exception and is restricted (see Phase 8); who may impersonate it is limited. | [platform] |

## 5. Secrets

| Requirement | How it is enforced | Status |
| --- | --- | --- |
| **Secrets in the platform secret store** | Provider API keys, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_DB_URL`, SSO client secret, optional `PDF_EXTRACT_OPENAI_COMPAT_API_KEY` live only in Vercel encrypted env vars / Supabase secrets. None are in the repo — `.gitignore` blocks `.env*` except the names-only `.env.example`; the adapters read names only and never log secret values (`repr=False` on secret config fields). | [config]+[platform] |
| **Rotation** | Documented rotation procedure in `RUNBOOK.md` (rotate provider keys and the Supabase service-role key on a schedule and on staff change; re-deploy picks up the new value with no code change). | [config (doc)] |

## 6. Data-access audit logs

| Requirement | How it is enforced | Status |
| --- | --- | --- |
| **Audit of data access** | Migration `0003` adds an append-only, client-isolated `access_audit` table and triggers that record every **write** (INSERT/UPDATE/DELETE) to each client-data table with client id, table, operation, row pk, DB role, JWT subject and app role. **Reads** (SELECT) cannot be captured by in-database triggers; enable Supabase query logs / `pgaudit` for read auditing and ship them to the platform log store (runbook). | [config] + [platform] |
| **Retention / offboarding** | Deleting a `documents` row cascades to its audit trail, chunks and embeddings (0001 `ON DELETE CASCADE`); blobs are removed by content-hash key. | [config] |

## 7. Network & platform hardening (GCP → Supabase/Vercel map)

| Original (GCP) | Supabase/Vercel equivalent | Status |
| --- | --- | --- |
| Cloud SQL private IP, regional HA | Supabase Postgres with network restrictions (allowed CIDRs / the project's pooler) and the platform's HA tier; connect via the pooled non-superuser string. | [platform] |
| VPC Service Controls around storage/DB/model APIs | Supabase network restrictions + Storage bucket RLS + per-client prefixes; RLS is the in-DB control plane. | [config]+[platform] |
| Cloud Audit Logs | `access_audit` (writes) + Supabase/pgaudit query logs + Vercel log drains (reads/requests). | [config]+[platform] |
| Secret Manager | Vercel encrypted env vars + Supabase secrets. | [platform] |
| CMEK | Supabase/Vercel platform-managed encryption at rest (CMEK not offered; documented limitation). | [platform] |
| HTTPS/transport | Vercel TLS + HSTS header (`vercel.json`); Supabase connections over TLS. | [config]+[platform] |

## 8. Done-when gate

- [x] Infrastructure config validates offline (plan/dry-run) — see the Phase-9 proof log
  for exactly which checks ran (migrations applied to a local pgvector Postgres;
  `vercel.json` / `config.toml` validated).
- [ ] **Staging deployment runs the pipeline end to end — [waiting] on captain Vercel +
  Supabase credentials.** `deploy/scripts/stage.sh` + `RUNBOOK.md` are prepared for a
  one-command run; no login or deploy was attempted.
- [x] This checklist covers every data-control and authentication item in Phase 9.
