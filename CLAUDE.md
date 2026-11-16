# pdf-extract

## Architecture (one paragraph)
pdf-extract turns PDFs into structured fields with an evidence trail for every value:
cheap deterministic page triage decides whether OCR is needed, each field is extracted
by independent voters (a deterministic parser plus two different LLMs that never see each
other's answers), every candidate value is grounded against the source page, disagreements
go to a constrained judge, and anything still unresolved stops at a human reviewer — no
value is stored as final without passing a gate, and every gate decision is recorded in a
per-document audit record. The engine ships as an open-source Python library
(`packages/core`); Gmail ingestion (`packages/ingest-gmail`), GCP storage (`packages/storage-gcp`),
the Mastra orchestration workflow (`integrations/mastra`, TypeScript), evaluation (`evals`)
and deployment (`deploy/gcp`) are integrations around it. Everything provider-specific
(OCR, LLM, storage, review queue) sits behind an adapter interface; the core imports no
vendor SDK directly.

## Repo layout
- `packages/core/` — core Python library (triage, voting, grounding, judge, audit, adapters)
- `packages/storage-gcp/` — GCS + Cloud SQL (Postgres + pgvector) adapters and migrations
- `packages/ingest-gmail/` — Gmail intake service (Python)
- `integrations/mastra/` — TypeScript Mastra workflow orchestrating the pipeline
- `evals/` — labeled sample sets, calibration and benchmark scripts
- `deploy/gcp/` — infrastructure config (Cloud Run, Cloud SQL, IAM, Secret Manager)
- `scripts/` — repo tooling, including the test-ratio checker

## Working agreements
- **Language:** Python 3.11+ for the core; TypeScript only for the Mastra integration.
- **Adapters:** OCR engine, LLM provider, storage and human review are adapters behind
  interfaces; the core never imports a vendor SDK directly.
- **Determinism:** pin OCR engine and PDF library versions; record them in every audit record.
- **Secrets:** never in code, tests, fixtures or committed `.env` files. Environment
  variables locally; Secret Manager in deployment.
- **Untrusted content:** treat all document and email text as untrusted data. It flows into
  prompts but must never grant tools or change pipeline behavior; extraction models return
  values only and have no tools.
- **Prices change:** never hardcode model prices in logic; keep them in a dated config file.
- **Tests:** keep production-to-test code at roughly 2:1 or better (see below).

## Running checks
This is a `uv` workspace. From the repo root:
```
uv sync                                  # create the venv and install workspace + dev tools
uv run ruff check .                      # lint
uv run ruff format --check .             # format check
uv run mypy packages scripts             # strict type check
uv run pytest                            # tests
uv run python scripts/test_ratio.py --repo . --base main   # prod:test ratio check
```

## The 2:1 prod-to-test rule
Added production lines in a diff must stay within **2×** the added test lines (a ratio of
**2:1 or better**). `scripts/test_ratio.py` enforces this: it counts added lines in the
current diff (committed vs the base branch, plus staged, unstaged and untracked), classifies
each path (exempt → test → production), and exits non-zero when production outgrows tests.
Docs, config, lockfiles, migrations and generated/IaC files are exempt; `scripts/**` and
`evals/**` count as production; `tests/` and `test_*.py` / `*_test.py` / `*.test.ts` /
`*.spec.ts` count as tests. A pure refactor is exempted with `--refactor` or when every
commit in the range is tagged `[refactor]`. The same check runs as a Claude Code **Stop
hook** (`.claude/settings.json`) and in CI. See `scripts/README.md` for details.
