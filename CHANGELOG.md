# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Nothing yet.

## [0.1.0] — 2026-11-17

First tagged release: the full pipeline, its adapters, the integrations around it, and the
open-source packaging. All workspace packages are versioned `0.1.0`.

> **Not yet published.** The open-source license (Apache-2.0 vs MIT) is pending, so there is no
> `LICENSE` file or license metadata and nothing is uploaded to PyPI. Install from source.

### Added

- **Core library (`pdf-extract-core`)** — the domain model, five async adapter Protocols
  (`OcrEngine`, `LlmProvider`, `BlobStore`, `RecordStore`, `ReviewQueue`), deterministic page
  triage, the three-voter voting gate with grounding and a pure decision table, the constrained
  judge with anonymized/shuffled candidates, the human-review fallback, validation rules, a
  dated cost model, audit queries, and shipped testing fakes + conformance suites.
- **Adapters** — Tesseract OCR; Anthropic Claude and Google Gemini LLM providers; an
  OpenAI-compatible provider for self-hosted open-weight models; local-filesystem blob store;
  in-memory and SQLite record stores; in-memory review queue; Supabase storage + retrieval
  (pgvector, RLS) and Gemini embeddings.
- **Integrations** — Gmail intake (`pdf-extract-ingest-gmail`), an HTTP service
  (`pdf-extract-service-api`) exposing the pipeline with a review suspend/resume seam, and a
  TypeScript Mastra workflow (`integrations/mastra`).
- **Evaluation** — the `evals` harness: field accuracy, escalation/human-review rates, cost per
  document and a single-model baseline comparison, plus triage-threshold calibration.
- **Deployment** — Supabase + Vercel configuration under `deploy/`.
- **Open-source packaging** — this `CHANGELOG.md`, `CONTRIBUTING.md`, GitHub issue and PR
  templates, `docs/BENCHMARKS.md`, a rewritten front-page `README.md` with the pipeline diagram
  and a core-only quickstart, and a `pdf-extract-examples` package (invoice, contract and
  Gmail-to-pipeline examples).

### Notes

- The core imports no vendor SDK; every provider sits behind an adapter Protocol.
- Tooling: `uv` workspace, `ruff`, `mypy --strict`, `pytest`, and the 2:1 prod-to-test ratio
  check (a Claude Code Stop hook and a CI job).

[Unreleased]: https://example.invalid/pdf-extract/compare/v0.1.0...HEAD
[0.1.0]: https://example.invalid/pdf-extract/releases/tag/v0.1.0
