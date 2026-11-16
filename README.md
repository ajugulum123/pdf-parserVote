# pdf-extract

Extract structured fields from PDFs with an evidence trail for every value. Cheap
deterministic checks run first; each field gets independent votes; values are grounded
against the source page; a constrained judge resolves disagreements; a human is the final
stop. Nothing is stored as final without passing a gate.

The engine ships as an open-source Python library (`packages/core`). Gmail ingestion, the
Mastra workflow, Google Cloud storage and deployment are integrations around it.

## Layout
| Path | Contents |
| --- | --- |
| `packages/core/` | Core library: triage, voting, grounding, judge, audit, adapters |
| `packages/storage-gcp/` | GCS + Cloud SQL (Postgres + pgvector) adapters and migrations |
| `packages/ingest-gmail/` | Gmail intake service (Python) |
| `integrations/mastra/` | TypeScript Mastra workflow (Phase 8) |
| `evals/` | Labeled sample sets, calibration and benchmark scripts (Phase 6) |
| `deploy/gcp/` | Infrastructure config (Phase 9) |
| `scripts/` | Repo tooling, including the test-ratio checker |

## Development
This is a [uv](https://docs.astral.sh/uv/) workspace (Python 3.11+).

```
uv sync                       # install the workspace and dev tooling
uv run ruff check .           # lint
uv run mypy packages scripts  # strict type checking
uv run pytest                 # run tests
```

Production-to-test code is held at 2:1 or better; see `scripts/README.md` and `CLAUDE.md`.
Secrets never live in the repository.
