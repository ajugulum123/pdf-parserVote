# pdf-extract-core

The core PDF-extraction library: the data model, the five adapter interfaces, deterministic
page triage, and a pipeline that wires them together and emits a per-document audit trail.
The core imports **no vendor SDK** — everything provider-specific sits behind an interface.
Its one third-party PDF dependency is PyMuPDF (pinned), used for page triage and for cropping
the page region shown to the judge.

## What's here (Phase 1)

### Domain types (`pdf_extract_core.models`)
Small, explicit, immutable Pydantic v2 models.

- **`Document` / `Page`** — a document is identified by `document_id(pdf_bytes)`, the
  SHA-256 of the raw PDF (`"sha256:<hex>"`, free dedupe). Each page records its rendered
  image size + DPI, the text-layer text, an optional `OcrResult` (words with boxes and
  confidence) and an optional `TriageResult` (`clean` / `messy` / `uncertain`).
- **`BoundingBox`** — `(x0, y0, x1, y1)`, origin top-left, tagged with a `CoordSpace`
  (`image_px` default, or `pdf_points`); the page's DPI makes the two convertible.
- **`FieldSchema` / `FieldSpec`** — a user-defined schema per document type; each field
  has a name, `FieldType`, description, a `Normalization` rule, and a `critical` flag.
- **`Vote`** — a voter's answer (`parser` / `llm_a` / `llm_b`): a value (raw + normalized)
  or an abstention with a reason.
- **`FieldDecision`** — final value, `DecisionPath` (`accepted` / `judge` / `human` /
  `rejected`), `GroundingResult` (found/not-found + page + bbox + snippet), all votes, the
  `JudgeResult` if escalated, and the `ReviewDecision` if a human resolved it.
- **`AuditRecord`** — one per document: every `GateDecision` with its reason, every
  `FieldDecision`, `VersionInfo` (Python, PDF library, OCR engine, per-role model+prompt),
  and a `CallUsage` per OCR/LLM call (tokens, latency, and cost).
- **`ModelConfig`** — the three LLM roles (`llm_a`, `llm_b`, and a separately configured
  `judge`), each a `ModelSpec(provider, model_name, prompt_version, input_mode?)`.

### Adapter interfaces (`pdf_extract_core.adapters`)
`typing.Protocol`s (runtime-checkable), so adapters in other packages conform
structurally without importing a base class. All I/O methods are `async`.

| Protocol | Responsibility | First concrete adapter |
| --- | --- | --- |
| `OcrEngine` | `ocr(page_image) -> OcrResult`; reports engine version | Tesseract |
| `LlmProvider` | `extract(page, schema, input_mode)` and `judge(...)`; reports token usage and model version | Claude, Gemini |
| `BlobStore` | `put` / `get` / `exists` for PDFs, images, OCR JSON | local filesystem |
| `RecordStore` | persist/fetch documents and audit records | in-memory + SQLite |
| `ReviewQueue` | `enqueue` a field and `await_decision` | in-memory |

### Helpers
- `document_id(bytes)` — content-hash id.
- `capture_versions(...)` — assembles `VersionInfo` from adapter-reported versions.
- `pricing.compute_cost(usage, pricebook)` — cost from a **dated price book**, never
  hardcoded; an unknown model is left unpriced (`None`), never guessed.
- `env.load_model_config(env)` — builds a `ModelConfig` from the documented environment
  variable names (see the repo-root `.env.example`); reads provider/model names, never
  secrets.
- `pipeline.run(document, schema, deps)` — orchestration. It wires the adapters and
  produces a complete `AuditRecord`. Page triage (Phase 2), the voting gate (Phase 3) and
  the judge escalation + human-review fallback (Phase 4) are all real.

### Page triage (`pdf_extract_core.triage`, Phase 2)
Labels each **page** `clean` / `messy` / `uncertain` with deterministic checks so OCR runs
only when needed. Tier 1 runs on every page with no model calls (characters and text
density, dictionary-word share, replacement/odd-Unicode/broken-ligature rates,
image-to-text area ratio, font ToUnicode decodability); Tier 2 adds an OCR pass and a
text-layer/OCR agreement check **only** for pages Tier 1 leaves unsettled. Signals combine
into one logistic-weighted score (`sigmoid(bias + Σ wᵢ·xᵢ)`, so a trained logistic
regression can replace the hand-set `TriageConfig` with no code change) and three
messy-biased bands.

- `triage_text(text)` — Tier-1 text-only; used by the pipeline for already-extracted pages.
- `triage_features(features)` / `triage_page(features, ocr=…)` — Tier 1 over
  `PdfPageFeatures`, with `triage_page` escalating to an OCR-backed Tier 2 when unsettled.
- `extract_features(pdf_bytes)` — the single PyMuPDF boundary (records the pinned PyMuPDF
  version in `VersionInfo`); the rest of triage is library-agnostic.
- CLI: `triage <pdf>` prints per-page bands and signals (`--json`, `--no-ocr`, `--dpi`). It
  uses the Tesseract OCR adapter when installed, imported lazily so the core never depends
  on it.

### Voting gate (Phase 3)
Each field gets three independent votes — a deterministic parser and two LLMs — that are
normalized, grounded against the page, and resolved by a pure decision table.

- **`normalize(value, spec, config)`** (`pdf_extract_core.normalize`) — canonicalizes a
  value for comparison per its `Normalization` rule: ISO dates, numbers/currency stripped
  of symbols and separators to a canonical numeric string, trimmed + case-folded text with
  a configurable synonym map. Total (never raises; falls back to trimmed text).
- **`ground(raw, normalized, page, spec, …)`** (`pdf_extract_core.grounding`) — confirms a
  value appears on the page: exact raw match → normalized-token match (so `$1,250.00` on
  the page grounds the normalized `1250`) → tight, configurable fuzzy match for OCR noise.
  Returns the page, snippet, match score and (for OCR matches) a union bounding box.
- **`pdf_extract_core.parsers`** — the deterministic-parser framework: a `FieldParser`
  Protocol, a `ParserRegistry` keyed by `doc_type`, `validate_value`, and the shipped
  example `InvoiceParser`. A parser **abstains** (omits a field) rather than voting "no".
- **`decide_field(...)`** (`pdf_extract_core.voting.table`) — the pure decision table:
  parser+LLM agreement accepts (logging any second-voter miss); both LLMs outvoting the
  parser, or three-way disagreement, escalates; a parser-abstained field accepts on
  grounded two-LLM agreement. **Critical** fields need parser+LLM or grounded both-LLM
  agreement (never LLM votes alone without grounding); **low-stakes** fields also accept
  two-LLM agreement and a single grounded value.
- **`VotingPolicy`** (`pdf_extract_core.voting.policy`) — the tunable levers: synonym map,
  grounding fuzzy threshold, and `skip_second_voter_on_clean` (the cost lever — on a clean
  page where the parser covers every field and agrees with LLM A, the second LLM call is
  skipped).
- **`pdf_extract_core.voting.metrics`** — `is_parser_outvoted` / `parser_outvoted_rate…`
  track the "parser X, both LLMs Y" rate per document type (a bad-text-layer signal).

### Judge escalation and human fallback (Phase 4)
A constrained judge resolves the fields the voting gate escalated; anything it cannot
resolve stops at a human. No value is stored as final without passing a gate.

- **`pdf_extract_core.judge`** — the judge pipeline.
  - `select_crop_bbox` / `crop_page_image` — show the judge only the relevant region: the
    union of the candidates' grounded `image_px` boxes, cut from the page PNG via PyMuPDF
    (whole page when there is no box; falls back to the whole page on any decode failure).
  - `build_candidates` — the candidate values **anonymized and shuffled** (opaque `cand-N`
    ids assigned after a seedable shuffle, no source labels or vote counts), the grounding
    aligned to each, and a pipeline-side `sources_by_value` map (never shown to the judge).
  - `validate_judge_result` — strict validation: the pick must be one of the candidates
    (**no new values**) and cite a snippet; anything else is malformed and counts as `none`.
  - `adjudicate` — runs the judge (the one network call), validates, re-grounds the pick,
    and returns a `JudgeOutcome`: accept the grounded pick, or route to a human with a
    `ReviewReason` (`judge_none`, `judge_ungrounded`, or — by policy — `judge_resolved_critical`).
  - `judge_source_wins` / `sample_judge_decisions` — audit hooks over stored `AuditRecord`s:
    how often each original source produced the value the judge chose, and a seedable sample
    of judge decisions for hand-checking.
- **`JudgePolicy`** (nested in `VotingPolicy.judge`) — the tunable levers: `shuffle_seed`
  (seedable for tests), `require_citation`, `review_judge_resolved_critical` (send a
  critical field the judge resolved alone to a human anyway), and `crop_padding_px`.
- **`pdf_extract_core.review`** — the human fallback. `build_review_item` packages only the
  field, its candidates and the page crop for the reviewer (never the whole document); the
  document stays pending until `ReviewQueue.await_decision` returns, and the reviewer's
  decision and identity are recorded in the `AuditRecord`. `collect_corrections(audit)`
  extracts every human-resolved field as typed `HumanCorrection` training/evaluation data.

### Testing utilities (`pdf_extract_core.testing`)
Shipped so adapter packages reuse them (install the `testing` extra for pytest):

- `samples` — factory helpers for valid sample objects.
- `fakes` — in-memory `Fake*` adapters (test doubles, **not** the shipped adapters).
- `conformance` — per-interface suites. Each adapter package subclasses one and
  implements a factory, holding its adapter to the same contract the fakes pass:

  ```python
  from pdf_extract_core.testing.conformance import BlobStoreConformance


  class TestLocalBlobStore(BlobStoreConformance):
      def make_blob_store(self):
          return LocalBlobStore(tmp_path)
  ```

## Requirements
Python 3.11+, `pydantic>=2.6`, `pymupdf` (pinned, for triage and judge cropping). No vendor SDKs. The `triage`
CLI uses the separate `pdf-extract-ocr-tesseract` adapter for Tier 2 OCR when it is
installed.

## Run the checks
From the repo root: `uv sync --all-packages` then `uv run pytest`, `uv run ruff check .`,
`uv run mypy packages scripts`.
