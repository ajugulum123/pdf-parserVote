# deploy/vercel

Vercel deployment config for the pdf-extract **core HTTP service** — the small HTTP/job
interface the Mastra workflow calls so the pipeline logic stays in the Python core.

## Entry point

The service lives at **`packages/service-api`** and exposes a Vercel Python Function at
**`packages/service-api/api/index.py`** with a module-level ASGI app named `app` (it calls
`pdf_extract_service.create_app()`). The function's dependencies — pinned third-party
packages plus the in-repo workspace packages — are declared in
**`packages/service-api/requirements.txt`**, which the service package owns; this folder
only carries the platform config (`vercel.json`), the ignore list, and the env manifest.

`vercel.json` here is the canonical config: its `functions` key `api/index.py` resolves
against the Vercel **Root Directory**, which `deploy/scripts/stage.sh` sets to
`packages/service-api` so Vercel builds only that function.

## Files

- `vercel.json` — regions, function memory/duration, catch-all rewrite to the ASGI entry,
  and baseline security response headers (HSTS, nosniff, DENY framing, no-referrer).
- `.vercelignore` — keeps dev/test/tooling out of the function bundle.
- `env.manifest.md` — the environment variable **names** the service reads (values set in
  the Vercel secret store, never committed).

## Identity & secrets

- The service runs as the Vercel project's own managed identity; it holds **no long-lived
  cloud key files**. Provider/Supabase credentials are Vercel encrypted env vars, rotated
  (see `deploy/SECURITY.md`).
- `VERCEL_TOKEN` is a deploy-time credential for CI / `stage.sh`, never added to the
  running function's environment.

## Validation

Offline checks that were run are recorded in the Phase-9 proof log. The **live staging
deploy is blocked on captain Vercel credentials** — see `deploy/RUNBOOK.md`.
