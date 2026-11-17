# Benchmarks

`pdf-extract` is designed to beat single-model extraction on **both** accuracy and cost: the
deterministic triage and parser avoid LLM calls where they add nothing, the second voter is
skipped when the parser and the first LLM already agree, and grounding + the judge catch
confident-but-wrong values a single model would emit. This page documents how the numbers are
produced and records the current results.

> [!IMPORTANT]
> **The committed results below are illustrative, not a public-set benchmark.** They come from a
> run with the **in-memory fake providers**, which replay recorded voter responses so the harness
> is deterministic and needs no API keys. They demonstrate the harness and the shape of the
> comparison — **not** real model accuracy. **Real numbers on a public document set are pending
> API keys** (`ANTHROPIC_API_KEY`, `GEMINI_API_KEY`); this page will be updated with them once the
> keys are available and the run is repeated with `--providers real`.

## What is measured

The Phase 6 eval harness ([`evals/`](../evals)) reports, per run:

- **Field-level accuracy** — overall, per document type and per field.
- **Accuracy vs. a single-model baseline** — the same documents extracted by one model alone,
  so the gain from the voting gate + judge is explicit.
- **Escalation rate** (fields sent to the judge or a human) and **human-review rate**.
- **Cost per document**, priced from the dated `config/prices.yaml` via the core's cost model.

It also draws a reproducible **audit sample** — random pages that passed every gate and fields
the judge resolved — for hand-checking the silent decisions no accuracy number would catch.

## Running it

From the repo root (a `uv` workspace):

```bash
# Illustrative run with the shipped fakes (no keys, deterministic) — regenerates the file below:
uv run python evals/run.py --out docs/benchmark-results

# Public-set run once keys exist (set ANTHROPIC_API_KEY and GEMINI_API_KEY first):
uv run python evals/run.py --providers real --dataset path/to/public_set.json --out out/
```

`--providers real` wires the live adapters (`pdf-extract-evals[real]`): Claude Sonnet (text
voter) and Opus (judge), Gemini (image voter), Tesseract OCR, the local blob and SQLite record
stores. Model and provider **names** come from the `PDF_EXTRACT_LLM_A/LLM_B/JUDGE_*` environment
variables; **no secrets are read from anywhere but the environment**, and nothing in the test
suite makes a live call.

The eval-set and labeled-page formats are documented in [`evals/README.md`](../evals/README.md)
and `evals/src/pdf_extract_evals/dataset.py`. To add a public document set, provide a labeled
`eval_set.json` and point `--dataset` at it.

## Current results (illustrative — fake providers)

The full generated report is in
[`docs/benchmark-results/run_report.md`](benchmark-results/run_report.md). Headline figures from
that run (5 synthetic documents, 18 fields):

| Metric | Value |
| --- | --- |
| Field accuracy (pipeline) | 18/18 (100.0%) |
| Field accuracy (single-model baseline) | 15/18 (83.3%) |
| Escalation rate (judge or human) | 3/18 (16.7%) |
| Human-review rate | 1/18 (5.6%) |
| Mean cost per document | $0.00492 |

These are fixture numbers: the fakes are configured so the pipeline resolves disagreements the
single-model baseline gets wrong, which is what the harness is built to surface — they are not a
claim about any model's real accuracy. The plan's sanity band for a ~3-page document is roughly
**$0.005–$0.05**; the cost model flags results far outside it.
