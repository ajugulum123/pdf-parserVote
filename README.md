# pdf-extract

**Extract structured fields from PDFs with an evidence trail for every value.**

Most PDF extraction asks one model for an answer and hopes it is right. `pdf-extract` treats
every field as a decision that has to earn its way to "final": cheap deterministic checks run
first, each field is answered by independent voters, every candidate value is **grounded**
against the source page, disagreements go to a constrained judge, and anything still unresolved
stops at a human. **No value is stored as final without passing a gate, and every gate decision
is recorded in a per-document audit record.**

The engine is an open-source Python library ([`packages/core`](packages/core)) that imports
**no vendor SDK** — the OCR engine, the LLM providers, blob storage and the human-review queue
all sit behind adapter interfaces. Gmail ingestion, an HTTP service, a Mastra workflow, Supabase
storage and deployment config are integrations around it.

> **Status:** `0.1.0`, first tagged release. **License:** _TODO_ — Apache-2.0 vs MIT is pending
> (see [License](#license)); until it is chosen there is no `LICENSE` file and the packages are
> **not published to PyPI**. Install from source (see [Installation](#installation)).

## Contents

- [How it works](#how-it-works)
- [How this differs from single-model and plain-consensus extraction](#how-this-differs-from-single-model-and-plain-consensus-extraction)
- [Installation](#installation)
- [Quickstart](#quickstart)
- [Plugging in real OCR and LLM providers](#plugging-in-real-ocr-and-llm-providers)
- [Configuration & environment variables](#configuration--environment-variables)
- [Examples](#examples)
- [Testing](#testing)
- [Evaluation & calibration](#evaluation--calibration)
- [Benchmarks](#benchmarks)
- [HTTP service & orchestration](#http-service--orchestration)
- [Deployment](#deployment)
- [Repository layout](#repository-layout)
- [Development](#development)
- [License](#license)

## How it works

```mermaid
flowchart TD
    PDF[PDF in] --> TRIAGE{Page triage<br/>deterministic, no model}
    TRIAGE -->|clean| TEXT[Use text layer]
    TRIAGE -->|messy / uncertain| OCR[OCR + page image]
    TEXT --> VOTE
    OCR --> VOTE

    subgraph VOTE[Per-field voting gate]
        P[Parser vote<br/>deterministic, may abstain]
        A[LLM A<br/>text mode]
        B[LLM B<br/>image mode]
    end

    VOTE --> GROUND{Grounded on<br/>the page?}
    GROUND -->|agree + grounded| ACCEPT[Accept]
    GROUND -->|disagree| JUDGE{Constrained judge<br/>anonymized + shuffled candidates}
    JUDGE -->|picks a grounded candidate| ACCEPT
    JUDGE -->|none / ungrounded / critical| HUMAN[Human review]
    HUMAN --> ACCEPT
    ACCEPT --> AUDIT[(Audit record<br/>every gate, vote, version, cost)]
    JUDGE --> AUDIT
    HUMAN --> AUDIT
```

1. **Page triage (deterministic, no model call).** Each *page* is labelled `clean`, `messy` or
   `uncertain` from structural signals — character density, dictionary-word share, replacement
   characters and broken ligatures, image-to-text area ratio, missing font ToUnicode maps —
   escalating to an OCR + text-layer agreement check only when Tier 1 can't settle it. Clean
   pages use the text layer; the rest get OCR plus the page image. Thresholds are biased toward
   `messy`, because a false *clean* creates silent bad data while a false *messy* only costs an
   OCR pass.
2. **Voting (three independent voters per field).** A deterministic **parser** (regex / layout
   rules per document type), **LLM A** reading the text, and **LLM B** reading the page image,
   prompted independently and never shown each other's answers. The parser **abstains** when it
   finds nothing — it never votes "no".
3. **Grounding (deterministic).** Every candidate value must literally appear on the page (exact
   match, then normalized-token match, then a tight fuzzy match for OCR noise). The result
   carries the page, snippet, score and bounding box.
4. **Decision table.** A pure function resolves the votes: agreement accepts; critical fields
   need parser + an LLM, or both LLMs *plus* grounding — never LLM votes alone; disagreement
   escalates. On a clean page where the parser and the first LLM already agree, the second LLM
   call is **skipped** (the biggest cost lever).
5. **Constrained judge.** Escalated fields go to a stronger model that sees a **crop** of the
   page region and the candidate values **anonymized and shuffled** (no source labels, no vote
   counts). It must pick one candidate or answer `none` — it may never invent a value — and its
   pick is re-grounded before acceptance.
6. **Human fallback.** When the judge answers `none`, its pick fails grounding, or (by policy) a
   critical field was resolved by the judge alone, the field goes to a reviewer who sees only the
   field, the candidates and the page crop. The document stays pending until the review returns.
7. **Audit record.** One per document: every gate decision and its reason, every field decision
   and its votes, the judge and review outcomes, the OCR/PDF/model/prompt **versions**, and the
   tokens, latency and **cost** of every call.

### How this differs from single-model and plain-consensus extraction

| | Single model | Plain consensus (N models vote) | **pdf-extract** |
| --- | --- | --- | --- |
| Cost control | — | pays N models on every field | **deterministic triage + parser first; second LLM skipped on clean agreement** |
| Deterministic signal | none | none | **a parser is a first-class voter that abstains, not an LLM** |
| Wrong-but-confident values | accepted | a confident majority still wins | **every value is grounded on the page; ungrounded values never pass** |
| Tie-breaking | n/a | majority vote / highest confidence | **a constrained judge that can only pick a grounded candidate or say `none`** |
| When unsure | guesses | guesses | **stops at a human; nothing final without a gate** |
| Explainability | a value | a value + counts | **a per-value evidence trail: votes, grounding, judge, versions, cost** |

LLM self-reported confidence is never a gate.

## Installation

The repository is a [uv](https://docs.astral.sh/uv/) workspace targeting **Python 3.11+**. The
root `pyproject.toml` picks up `packages/*`, `evals` and `examples` as workspace members; the
core and every adapter is its own package, so you install only what you need.

**Full workspace (contributors, evals, running the whole pipeline):**

```bash
uv sync --all-packages      # create the venv and install every workspace member + dev tools
```

**Core only (just the library — no vendor SDKs, no network):**

```bash
# The license is not yet chosen, so nothing is on PyPI; install from a clone of this repo:
python -m venv .venv && source .venv/bin/activate
pip install ./packages/core           # installs pdf-extract-core
```

Each adapter package installs the same way (`pip install ./packages/llm-anthropic`, etc.), or
pull them all in at once with `uv sync --all-packages`. The core has no vendor dependency; the
adapter packages carry their own (`anthropic`, `google-genai`, `asyncpg`, `httpx`, …). The
Tesseract adapter drives the `tesseract` binary directly and needs no third-party OCR SDK.

> Installing from PyPI (`pip install pdf-extract-core`) is **blocked until the license is
> chosen** — see [License](#license).

## Quickstart

Runs a one-page invoice through the whole pipeline with in-memory fakes standing in for the OCR
engine and the two LLM voters + judge — **no API keys, no network**. It needs only the core
package.

```bash
pip install ./packages/core          # installs pdf-extract-core
python quickstart.py                 # the script below
```

```python
# quickstart.py
import asyncio
from datetime import UTC, datetime

from pdf_extract_core import (
    Document,
    FieldSchema,
    FieldSpec,
    FieldType,
    InvoiceParser,
    Normalization,
    Page,
    PipelineDeps,
    document_id,
    run,
)
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)
from pdf_extract_core.testing.samples import make_model_config, make_price_book

PDF_BYTES = b"%PDF-1.7\n(demo invoice)\n%%EOF"
PAGE_TEXT = "ACME Supplies\nInvoice INV-1001\nDate: 2026-03-14\nTotal: $4,250.00\n"

schema = FieldSchema(
    doc_type="invoice",
    fields=(
        FieldSpec(
            name="invoice_number",
            type=FieldType.STRING,
            description="The invoice id.",
            normalization=Normalization.TRIM_CASEFOLD,
            critical=True,
        ),
        FieldSpec(
            name="total",
            type=FieldType.CURRENCY,
            description="The grand total.",
            normalization=Normalization.CURRENCY,
            critical=True,
        ),
        FieldSpec(
            name="invoice_date",
            type=FieldType.DATE,
            description="The issue date.",
            normalization=Normalization.ISO_DATE,
            critical=True,
        ),
    ),
)
page = Page(
    page_number=1,
    image_key="demo/page-1.png",
    image_width=1700,
    image_height=2200,
    dpi=200,
    text_layer=PAGE_TEXT,
)
document = Document(
    document_id=document_id(PDF_BYTES),
    client_id="demo",
    pdf_key="demo/original.pdf",
    pages=(page,),
    created_at=datetime.now(UTC),
)

values = {"invoice_number": "INV-1001", "total": "$4,250.00", "invoice_date": "2026-03-14"}
deps = PipelineDeps(
    ocr=FakeOcrEngine(),
    llm_a=FakeLlmProvider(role="llm_a", values=values),  # text voter
    llm_b=FakeLlmProvider(role="llm_b", values=values),  # image voter
    judge=FakeLlmProvider(role="judge"),
    blob=FakeBlobStore(),
    record=FakeRecordStore(),
    review=FakeReviewQueue(),
    pricebook=make_price_book(),
    models=make_model_config(),
    parser=InvoiceParser(),  # the abstaining third voter
)

audit = asyncio.run(run(document, schema, deps))
for d in audit.field_decisions:
    print(
        f"{d.field_name:<16} = {d.final_value!r:<12} [{d.path.value}] "
        f"grounded={d.grounding.status.value} snippet={d.grounding.snippet!r}"
    )
print("gates:", [(g.gate, g.outcome) for g in audit.gate_decisions])
```

Expected output (abridged) — every field is accepted with grounding, and the clean page skips
the second voter:

```
invoice_number   = 'inv-1001'    [accepted] grounded=found snippet='INV-1001'
total            = '4250'        [accepted] grounded=found snippet='$4,250.00'
invoice_date     = '2026-03-14'  [accepted] grounded=found snippet='2026-03-14'
gates: [('triage', 'clean'), ('second_voter', 'skipped'), ('voting', 'accepted'), ...]
```

The same script ships as a console entry point (`pdf-extract-quickstart`) and a runnable module
in the [`examples`](examples) package (`python -m pdf_extract_examples.quickstart`).

## Plugging in real OCR and LLM providers

The fakes above implement the same [adapter Protocols](packages/core/src/pdf_extract_core/adapters)
as the shipped adapters. To run for real, install the adapter packages and swap them into
`PipelineDeps` — no core code changes:

| Role | Protocol | Shipped adapter(s) | Env vars (names only; secrets come from your environment) |
| --- | --- | --- | --- |
| OCR | `OcrEngine` | [`pdf-extract-ocr-tesseract`](packages/ocr-tesseract) | `TESSERACT_CMD` |
| LLM A (text) | `LlmProvider` | [`pdf-extract-llm-anthropic`](packages/llm-anthropic) | `ANTHROPIC_API_KEY`, `PDF_EXTRACT_LLM_A_PROVIDER/_MODEL` |
| LLM B (image) | `LlmProvider` | [`pdf-extract-llm-gemini`](packages/llm-gemini) | `GEMINI_API_KEY`, `PDF_EXTRACT_LLM_B_PROVIDER/_MODEL` |
| Judge | `LlmProvider` | [`pdf-extract-llm-anthropic`](packages/llm-anthropic) (Opus) | `PDF_EXTRACT_JUDGE_PROVIDER/_MODEL` |
| Self-hosted LLM | `LlmProvider` | [`pdf-extract-llm-openai-compatible`](packages/llm-openai-compatible) (vLLM / Ollama) | `PDF_EXTRACT_OPENAI_COMPAT_BASE_URL`, `PDF_EXTRACT_OPENAI_COMPAT_API_KEY` |
| Blob store | `BlobStore` | [`pdf-extract-blobstore-local`](packages/blobstore-local), [`pdf-extract-storage-supabase`](packages/storage-supabase) | `PDF_EXTRACT_BLOB_DIR` / `SUPABASE_*` |
| Record store | `RecordStore` | [`pdf-extract-recordstore-sql`](packages/recordstore-sql) (SQLite), [`pdf-extract-storage-supabase`](packages/storage-supabase) (Postgres + pgvector + RLS) | `PDF_EXTRACT_SQLITE_PATH` / `SUPABASE_DB_URL` |
| Review queue | `ReviewQueue` | [`pdf-extract-reviewqueue-memory`](packages/reviewqueue-memory) | — |
| Embeddings (retrieval) | — | [`pdf-extract-embeddings-gemini`](packages/embeddings-gemini) | `GEMINI_API_KEY`, `PDF_EXTRACT_EMBEDDING_*` |

An adapter only has to satisfy the Protocol; `pdf_extract_core.testing.conformance` ships the
same contract suite the fakes pass, so your own adapter can be held to it. `load_model_config`
reads the provider/model **names** from the environment (never secrets). The core never calls a
network itself — it calls your adapters. See [`.env.example`](.env.example) for the full set of
variable names and [Configuration](#configuration--environment-variables) below.

To get the raw votes, grounding and candidates for your own UI, call the pieces directly:
`decide_field`, `ground`, `build_candidates`, `adjudicate` and `build_review_item` are all public
on `pdf_extract_core`.

## Configuration & environment variables

The core takes no configuration itself — it reads provider/model **names** through
`pdf_extract_core.env.load_model_config`, and each adapter reads its own settings. **Secrets are
never committed:** copy [`.env.example`](.env.example) to `.env.local`, fill it in locally, and
in deployment set these in the platform secret store (see [Deployment](#deployment)). Model
prices are **data, not code** — they live, dated and sourced, in
[`config/prices.yaml`](config/prices.yaml) and are read by `pdf_extract_core.pricing`.

The complete set of variables, grouped as in `.env.example`:

### LLM provider secrets (consumed by the vendor adapter packages)

| Variable | Secret | Purpose |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | ✅ | Anthropic API key for the Claude adapter (text voter + judge) |
| `GEMINI_API_KEY` | ✅ | Google Gemini API key for the Gemini adapter (image voter + embeddings) |

### LLM role configuration (read by `load_model_config`)

| Variable | Example | Purpose |
| --- | --- | --- |
| `PDF_EXTRACT_LLM_A_PROVIDER` | `anthropic` | Voter A (text) provider |
| `PDF_EXTRACT_LLM_A_MODEL` | `claude-sonnet-5-5` | Voter A model name |
| `PDF_EXTRACT_LLM_B_PROVIDER` | `google` | Voter B (image) provider |
| `PDF_EXTRACT_LLM_B_MODEL` | a current Gemini model | Voter B model name |
| `PDF_EXTRACT_JUDGE_PROVIDER` | `anthropic` | Judge provider |
| `PDF_EXTRACT_JUDGE_MODEL` | `claude-opus-5-5` | Judge model name |

### Adapter configuration (OCR / local storage)

| Variable | Purpose |
| --- | --- |
| `TESSERACT_CMD` | Path to the `tesseract` binary for the OCR adapter |
| `PDF_EXTRACT_BLOB_DIR` | Local directory root for the filesystem `BlobStore` |
| `PDF_EXTRACT_SQLITE_PATH` | Path to the SQLite database file for the `RecordStore` |

### Supabase storage & retrieval (`packages/storage-supabase`)

| Variable | Secret | Purpose |
| --- | --- | --- |
| `SUPABASE_URL` | | Supabase project base URL (Storage REST API) |
| `SUPABASE_SERVICE_ROLE_KEY` | ✅ | Supabase service-role key (Storage auth header) |
| `SUPABASE_DB_URL` | ✅ | Postgres connection URL (asyncpg) for the `RecordStore` |
| `PDF_EXTRACT_STORAGE_BUCKET` | | Supabase Storage bucket for originals, page images, OCR JSON |

### Embeddings (`packages/embeddings-gemini`; reuses `GEMINI_API_KEY`)

| Variable | Purpose |
| --- | --- |
| `PDF_EXTRACT_EMBEDDING_PROVIDER` | Embedding provider, e.g. `gemini` |
| `PDF_EXTRACT_EMBEDDING_MODEL` | Embedding model name |
| `PDF_EXTRACT_EMBEDDING_DIM` | Vector dimension (must match the `chunks.embedding` column, `768`) |

### Deployment (Vercel)

| Variable | Secret | Purpose |
| --- | --- | --- |
| `VERCEL_TOKEN` | ✅ | Vercel API token for deploy-time CI / `stage.sh` (never added to the running function's env) |

### Self-hosted / hybrid models (`packages/llm-openai-compatible`)

| Variable | Secret | Purpose |
| --- | --- | --- |
| `PDF_EXTRACT_OPENAI_COMPAT_BASE_URL` | | OpenAI-compatible endpoint root up to `/v1`, e.g. `http://localhost:8000/v1` (vLLM / Ollama) |
| `PDF_EXTRACT_OPENAI_COMPAT_API_KEY` | ✅ (optional) | Bearer token for the endpoint; local servers often need none |

### Gmail intake (`packages/ingest-gmail`)

| Variable | Purpose |
| --- | --- |
| `PDF_EXTRACT_GMAIL_INTAKE_ADDRESS` | Dedicated intake mailbox, e.g. `invoices@…` |
| `PDF_EXTRACT_GMAIL_PUBSUB_TOPIC` | Pub/Sub topic for Gmail push notifications |
| `PDF_EXTRACT_GMAIL_PUBSUB_SUBSCRIPTION` | Pub/Sub subscription for Gmail push notifications |
| `PDF_EXTRACT_GMAIL_DELEGATION_SA` | Service account for domain-wide delegation |

The HTTP service also honours `PDF_EXTRACT_SERVICE_HOST` / `PDF_EXTRACT_SERVICE_PORT` to override
its bind address (see [HTTP service & orchestration](#http-service--orchestration)).

## Examples

Runnable, deterministic, no keys — see [`examples/`](examples):

- **Quickstart** (`pdf_extract_examples.quickstart`) — the quickstart above, verbatim and runnable.
- **Invoice** (`pdf_extract_examples.invoice`) — the `InvoiceParser` as the abstaining third voter.
- **Contract** (`pdf_extract_examples.contract`) — no parser; a disagreement escalates to the judge.
- **Gmail → pipeline** (`pdf_extract_examples.gmail_pipeline`) — the `handoff_pdf` intake boundary
  feeding a prepared page into `pipeline.run`.

```bash
uv run python -m pdf_extract_examples.quickstart
uv run python -m pdf_extract_examples.invoice
uv run python -m pdf_extract_examples.contract
uv run python -m pdf_extract_examples.gmail_pipeline
```

## Testing

Tests are deterministic and need no API keys or network — everything runs against the shipped
in-memory fakes. From the repo root:

```bash
uv run pytest                          # the whole workspace
uv run pytest packages/core            # one package
uv run pytest packages/service-api     # the HTTP service (FastAPI TestClient)
```

`pytest` collects `packages/`, `examples/tests/`, `evals/tests/` and `scripts/tests/`
(see `[tool.pytest.ini_options]` in [`pyproject.toml`](pyproject.toml)). Adapter authors can
hold their own implementations to the same bar: `pdf_extract_core.testing.conformance` ships the
contract suites that the fakes and shipped adapters pass. The TypeScript Mastra integration has
its own suite (`npm test` under [`integrations/mastra`](integrations/mastra), including a real
end-to-end against the Python service).

Lint, format and strict type checks:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy packages scripts examples
```

The repository also enforces a **2:1 production-to-test ratio** on each diff; see
[Development](#development).

## Evaluation & calibration

The [`evals/`](evals) package (Phase 6) measures how well the whole pipeline extracts against
ground truth, what it costs, and where triage should draw its clean/messy line — on a small
committed fixture set, with **no API keys** and no live network calls. From the repo root:

```bash
uv run python evals/run.py        --out evals/output   # accuracy, escalation, cost vs. baseline
uv run python evals/calibrate.py  --out evals/output   # triage threshold sweep
```

- **`run.py`** replays the committed eval set through the real pipeline and writes
  `run_report.md`: field-level accuracy (overall, per field, per document type), the escalation
  rate (judge or human), the human-review rate, cost per document (priced from
  `config/prices.yaml`), and a comparison against a single-model baseline. It also writes
  `audit_sample.md`, a reproducible random sample of pages that passed every gate and fields the
  judge resolved, for hand-checking the silent decisions no accuracy number would catch. Flags:
  `--dataset`, `--seed` (audit sample) and `--providers` (`fake` by default, `real` with keys).
- **`calibrate.py`** scores the labeled page set with deterministic triage and sweeps candidate
  thresholds into `calibration_report.md`, with the false-clean and false-messy rate at each
  threshold and a recommended, messy-biased cut. Flags: `--pages`, `--out`.

Committed fixtures live in `evals/datasets/` (`eval_set.json` carries schemas, labeled
documents and the **recorded voter responses** so a run is deterministic without keys;
`labeled_pages.json` holds pages marked `clean`/`messy`). Output goes to a git-ignored directory
(default `evals/output/`) and is never committed. Once API keys exist, `--providers real` wires
the live adapters (`pdf-extract-evals[real]`). Code under `evals/` counts as production for the
2:1 ratio check. See [`evals/README.md`](evals/README.md) for details.

## Benchmarks

Accuracy, escalation rate, human-review rate and **cost per document vs. a single-model
baseline** are produced by the Phase 6 eval harness. See [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md)
for the command and the results table. Numbers on a public document set require real API keys;
the committed results are an **illustrative fake-provider run** and are clearly marked as such —
real public-set numbers are pending keys.

## HTTP service & orchestration

[`packages/service-api`](packages/service-api) is a small async HTTP service (FastAPI) that runs
`pdf_extract_core.pipeline.run` and turns the blocking human-review step into an HTTP-visible
**suspend/resume** seam. It holds **no business logic** — triage, voting, grounding, the judge
and review routing all stay in the core; this layer only wires adapters, starts the run on a
background task, and exposes the review seam.

| Method & path | Purpose |
| --- | --- |
| `GET /healthz` | Liveness |
| `POST /v1/runs` | Start a run; returns its settled `RunState` |
| `GET /v1/runs/{run_id}` | Current `RunState` |
| `POST /v1/runs/{run_id}/reviews` | Resolve a pending review; returns the new `RunState` |
| `POST /v1/validate` | Run the core validation rules over a set of settled values |

`RunState.status` is one of `running`, `awaiting_review`, `completed`, `failed`. The service is
**keyless by default** (in-memory fakes + the real in-memory review queue); real adapters wire in
from the environment behind the same `PipelineDeps` seam. Run it locally:

```bash
uv run pdf-extract-service      # serves on 127.0.0.1:8099 (PDF_EXTRACT_SERVICE_HOST/_PORT override)
```

[`integrations/mastra`](integrations/mastra) is the TypeScript **Mastra workflow** that
orchestrates the pipeline by calling this service over HTTP (never reimplementing extraction
logic), using Mastra's suspend/resume for the review step:

```
intake → domain + auth check → start pipeline → review (suspend/resume) → validate → finalize
```

It needs Node ≥ 22.13 and a running service; see [`integrations/mastra/README.md`](integrations/mastra/README.md).

## Deployment

[`deploy/`](deploy) holds infrastructure configuration for **Supabase** (Postgres + pgvector +
Storage + Auth with RLS) and **Vercel** (the core HTTP service) — the lightweight hosting that
replaces the original Google Cloud design. **Secrets never live in the repository**; the running
service uses the platform's managed identity and encrypted env vars.

- [`deploy/vercel/`](deploy/vercel) — the core HTTP service deployment config (`vercel.json`,
  `.vercelignore`, env manifest). The service's Vercel Python Function entry is
  `packages/service-api/api/index.py` (a module-level ASGI `app`); its dependencies are declared
  in `packages/service-api/requirements.txt`.
- [`deploy/supabase/`](deploy/supabase) — `config.toml` and the auth/roles/RLS migration
  (`0003_auth_roles_rls.sql`: JWT → client/role binding, the four app roles, the `access_audit`
  log). Base schema migrations stay in `packages/storage-supabase`;
  [`deploy/supabase/migrations/README.md`](deploy/supabase/migrations/README.md) gives the full
  apply order.
- [`deploy/scripts/stage.sh`](deploy/scripts/stage.sh) — one-command staging deploy (dry-run by
  default; refuses to deploy without `--deploy` and credentials).
- [`deploy/SECURITY.md`](deploy/SECURITY.md) — the security checklist (**start here**): deployment
  modes, SSO+MFA, client-id-in-token → RLS, roles, least-privilege identities, secrets + rotation,
  data-access audit logs.
- [`deploy/RUNBOOK.md`](deploy/RUNBOOK.md) — step-by-step staging deploy, rollback, rotation, and
  the bring-your-own-account path.

**Deployment modes** (detail in `deploy/SECURITY.md`): default (commercial models, local
OCR/parser/grounding) · self-hosted (open-weight models via `packages/llm-openai-compatible`) ·
hybrid (local voters, commercial judge on cropped regions only) · bring-your-own-account
(client's own Supabase + Vercel). Config validates offline; a live staging deploy is waiting on
Supabase + Vercel credentials.

## Repository layout

| Path | Contents |
| --- | --- |
| [`packages/core/`](packages/core) | **The library**: triage, voting, grounding, judge, audit, adapter interfaces |
| [`packages/ocr-tesseract/`](packages/ocr-tesseract) | Tesseract `OcrEngine` adapter |
| [`packages/llm-anthropic/`](packages/llm-anthropic), [`packages/llm-gemini/`](packages/llm-gemini) | Claude (text + judge) and Gemini (image) `LlmProvider` adapters |
| [`packages/llm-openai-compatible/`](packages/llm-openai-compatible) | OpenAI-compatible adapter for self-hosted open-weight models |
| [`packages/blobstore-local/`](packages/blobstore-local), [`packages/recordstore-sql/`](packages/recordstore-sql), [`packages/reviewqueue-memory/`](packages/reviewqueue-memory) | Local filesystem, SQLite and in-memory adapters |
| [`packages/storage-supabase/`](packages/storage-supabase), [`packages/embeddings-gemini/`](packages/embeddings-gemini) | Supabase storage + retrieval (pgvector, RLS) and Gemini embeddings |
| [`packages/ingest-gmail/`](packages/ingest-gmail) | Gmail intake: push, SPF/DKIM/DMARC, dedup, isolated attachment parsing |
| [`packages/service-api/`](packages/service-api) | HTTP service exposing the pipeline with a review suspend/resume seam |
| [`integrations/mastra/`](integrations/mastra) | TypeScript Mastra workflow orchestrating the pipeline |
| [`config/`](config) | Dated model price book (`prices.yaml`) |
| [`examples/`](examples) | Runnable examples (quickstart, invoice, contract, Gmail) |
| [`evals/`](evals) | Labeled sample sets, calibration and the benchmark harness |
| [`deploy/`](deploy) | Supabase + Vercel deployment config |
| [`docs/`](docs) | Benchmarks and benchmark results |
| [`scripts/`](scripts) | Repo tooling, including the test-ratio checker |

## Development

A [uv](https://docs.astral.sh/uv/) workspace (Python 3.11+). The root picks up `packages/*`,
`examples` and `evals` as members.

```bash
uv sync --all-packages                 # create the venv and install the workspace + dev tools
uv run ruff check . && uv run ruff format --check .
uv run mypy packages scripts examples  # strict type checking
uv run pytest                          # tests
uv run python scripts/test_ratio.py --repo . --base main   # 2:1 prod:test ratio
```

The **2:1 rule**: added production lines in a diff must stay within 2× the added test lines.
`scripts/test_ratio.py` enforces it (also wired as a Claude Code Stop hook and in CI); docs,
config, lockfiles, migrations and generated/IaC files are exempt, `scripts/**` and `evals/**`
count as production, and a pure refactor is exempted with `--refactor`. See
[`CONTRIBUTING.md`](CONTRIBUTING.md) for the full contributor guide and the 2:1 rule, and
[`CHANGELOG.md`](CHANGELOG.md) for release notes. Secrets never live in the repository.

## License

**TODO:** the open-source license is **not yet chosen** — it will be **Apache-2.0 or MIT**.
Until the choice is made, this repository ships **no `LICENSE` file** and the packages carry **no
license metadata**, and they must **not** be published to PyPI. When the choice is made, a
`LICENSE` file and `license` metadata will be added and this section updated. Until then all
rights are reserved by the authors.
