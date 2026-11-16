# pdf-extract-core

The core PDF-extraction library: the data model, the five adapter interfaces, and a
stubbed pipeline that wires them together and emits a per-document audit trail. The core
imports **no vendor SDK** — everything provider-specific sits behind an interface.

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
- `pipeline.run(document, schema, deps)` — the **stubbed** orchestration. It wires the
  adapters and produces a complete `AuditRecord`; the real triage, voting-table and
  judge/human logic replace the placeholder branches in Phases 2-4.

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
Python 3.11+, `pydantic>=2.6`. No vendor SDKs.

## Run the checks
From the repo root: `uv sync --all-packages` then `uv run pytest`, `uv run ruff check .`,
`uv run mypy packages scripts`.
