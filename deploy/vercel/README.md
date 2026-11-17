# deploy/vercel

Vercel deployment config for the pdf-extract **core HTTP service** — the small HTTP/job
interface the Mastra workflow calls so the pipeline logic stays in the Python core.

## Entry point (assumption, reconcile on rebase)

The service itself is being built in parallel at **`packages/service-api`** and has not
landed on `main` yet. This config assumes that package exposes a Vercel Python Function at
**`api/index.py`** with an ASGI app named `app` (FastAPI/Starlette or equivalent). When
`service-api` lands:

- confirm the entry path and ASGI variable, and adjust `vercel.json`'s `functions` key and
  the `rootDirectory` used by `deploy/scripts/stage.sh` if they differ (one line each);
- the function's `requirements.txt` / build is owned by `service-api`; this folder only
  carries the platform config (`vercel.json`), the ignore list, and the env manifest.

`vercel.json` here is the canonical config. `deploy/scripts/stage.sh` sets the Vercel
**Root Directory** to the service package so Vercel builds only that function.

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
