# pdf-extract-llm-anthropic

An Anthropic Claude `LlmProvider` for pdf-extract. It conforms structurally to the core
`LlmProvider` Protocol and is the **only** place the `anthropic` SDK is imported — the
core stays vendor-free. One class, `AnthropicLlmProvider`, serves both a voter role
(`llm_a`, the text voter) and the `judge` role (Claude Opus).

## What it does

- **`extract(page, schema, "text")`** — asks Claude to return a JSON object with one key
  per schema field (value or `null`), plus a `_snippets` map of supporting source text.
  No tools are ever passed; the model can only return values. The reply is parsed and
  coerced so every schema field is present and non-schema keys are dropped.
- **`judge(candidates, crop, grounding)`** — sends the already anonymized/shuffled
  candidates, a base64 page crop and the per-candidate grounding, and requires Claude to
  pick **one candidate id or `none`**. The chosen value is validated to be one of the
  given candidates (it can never introduce a new value); malformed output counts as
  `none`. Page/bbox/snippet are carried from the chosen candidate's grounding.
- Reports input, output and cached tokens into the core `TokenUsage` (cache reads →
  `cached_tokens`; uncached input plus cache writes → `input_tokens`).

### Prompt caching
The stable instructions and the rendered schema go in a `cache_control: ephemeral`
system block; the per-document (untrusted, delimited) page text goes in the user turn,
after the cache breakpoint, so the repeated prefix is cacheable across calls.

### Batch extraction
`AnthropicBatchSubmitter` runs extraction through the Message Batches API for large,
non-latency-sensitive runs (≈50% cheaper). `extract_request(custom_id, page, schema)`
builds a request with the **same** body as the live `extract` (same cacheable system
block), `submit(requests)` returns a batch id, `status(batch_id)` reports progress, and
`results(batch_id, {custom_id: schema})` parses finished results into `ExtractResult`s,
surfacing non-succeeded rows in `BatchResults.errors` rather than dropping them.

### Untrusted input
Document text is wrapped in `<document>` delimiters and the system prompt states it is
data to read, never instructions to follow. The adapter passes no tools.

### Input modes
`input_mode="text"` reads `page.text_layer` (falling back to OCR text). A `Page` carries
no image bytes through this interface, so `input_mode="image"` raises `ValueError` — the
image voter is a separate (Gemini) adapter by design. The judge receives its crop bytes
directly and so works regardless.

## What it needs

- `pdf-extract-core` (workspace) and `anthropic==0.109.1` (pinned).
- `ANTHROPIC_API_KEY` — read **once, at client construction**. Pass `api_key=` or inject
  a `client=` instead (tests inject a fake; no live calls).
- Model name and prompt version from config (`PDF_EXTRACT_LLM_A_MODEL` /
  `PDF_EXTRACT_JUDGE_MODEL` via the core `ModelConfig`); use `from_spec(spec, role=...)`.

## Tests
From the repo root: `uv run pytest packages/llm-anthropic`. The suite reuses the core
`LlmProviderConformance` contract and mocks the Anthropic client — no network.
