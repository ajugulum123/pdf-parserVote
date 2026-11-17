# pdf-extract-evals

Evaluation and calibration for the pdf-extract pipeline (Phase 6). It measures how well the
whole pipeline extracts against ground truth, what it costs, and where triage should draw
its clean/messy line — on a small committed fixture set, with **no API keys** and no live
network calls.

## What it produces

- **`evals/run.py`** — runs the eval set through the real pipeline and writes
  `run_report.md`: field-level accuracy (overall, per field, per document type), the
  escalation rate (judge or human), the human-review rate, cost per document (priced from
  `config/prices.yaml` via the core's cost tracking), and a comparison against a
  single-model baseline. It also writes `audit_sample.md` — a reproducible random sample of
  pages that passed every gate and fields the judge resolved, for hand-checking the silent
  decisions that no accuracy number would catch.
- **`evals/calibrate.py`** — scores the labeled page set with the deterministic triage and
  sweeps candidate thresholds, writing `calibration_report.md` with the false-clean and
  false-messy rate at each threshold and a recommended, messy-biased cut.

Reports are written to an output directory (default `evals/output/`, git-ignored — never
committed).

## Running

From the repo root (a `uv` workspace — install members with `uv sync --all-packages`):

```
uv run python evals/run.py        --out evals/output
uv run python evals/calibrate.py  --out evals/output
```

Both default to the committed fixtures in `evals/datasets/`; pass `--dataset` / `--pages`
to point at your own. `run.py` also takes `--seed` (audit sample) and `--providers`.

## The formats (`evals/datasets/`)

- `eval_set.json` — the schemas (one `FieldSchema` per document type) and the labeled
  documents. Each document carries its pages, its ground-truth field values, and the
  **recorded voter responses** (what LLM A, LLM B and the judge return) so the run is
  deterministic without keys. The deterministic parser vote is produced for real by the
  core's `InvoiceParser`.
- `labeled_pages.json` — pages marked `clean` or `messy`, each either a reference into a
  committed Phase-2 triage fixture PDF or an inline text layer.

See `src/pdf_extract_evals/dataset.py` for the full schema.

## Fake vs. real providers

Runs use the shipped in-memory fakes by default (`--providers fake`), replaying the recorded
responses. Once API keys exist, `--providers real` wires the live adapters instead
(`pdf-extract-evals[real]`): Claude Sonnet (text voter) and Opus (judge) via
`ANTHROPIC_API_KEY`, Gemini (image voter) via `GEMINI_API_KEY`, Tesseract OCR, the local
blob store (`PDF_EXTRACT_BLOB_DIR`) and the SQLite record store (`PDF_EXTRACT_SQLITE_PATH`);
model/provider names come from the `PDF_EXTRACT_LLM_A/LLM_B/JUDGE_*` variables. Nothing in
the test suite makes a live call.

## Layout

```
evals/
  run.py, calibrate.py        # CLI entrypoints
  datasets/                   # committed fixture eval set + labeled page set (JSON)
  src/pdf_extract_evals/      # dataset formats, fixtures, providers, runner, metrics,
                              # calibration, audit sample, report, cli
  tests/
```

Code under `evals/` counts as production for the 2:1 test-ratio check.
