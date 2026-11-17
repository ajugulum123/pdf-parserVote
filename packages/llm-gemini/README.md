# pdf-extract-llm-gemini

A concrete `LlmProvider` (the interface in `pdf_extract_core.adapters.llm`) backed by the
official [`google-genai`](https://pypi.org/project/google-genai/) SDK. Gemini is the
pipeline's **image-mode voter** (`llm_b`): it reads the rendered page image (or, in text
mode, the page's text layer) and returns structured values only.

## What it does
- **`extract(page, schema, input_mode)`** — returns an `ExtractResult` with every schema
  field present (its value or an explicit `None`), an optional source snippet per field,
  and token usage. Output is constrained to a JSON schema built from the `FieldSchema`.
- **`judge(candidates, crop, grounding)`** — shows the anonymized candidates and the image
  crop to the model and returns the one best-supported candidate, or `none`. The choice is
  a candidate **id** mapped back to its value, so the judge can never invent a new value.
- Reports `TokenUsage` (input / output / cached) from the response's `usage_metadata`.
- The SDK is isolated to `transport.py`; the rest of the package is SDK-free.

### Context caching
`provider.create_extract_cache(schema)` caches the stable extraction system instruction and
response schema and returns a handle; it is stored on the provider (and may be passed as the
`cached_content` constructor arg) so later `extract` calls read the instruction from cache
instead of re-billing it. The per-document page content is always sent fresh.

### Batch extraction
`GeminiBatchExtractor` runs extraction through the Gemini Batch API (~50% cheaper) for
large, non-latency-sensitive runs. `build_item(key, page, schema, input_mode)` assembles the
same parts the live provider sends, `submit(items)` returns a batch job name, and
`results(job_name, {key: schema})` parses responses back into `ExtractResult`s keyed by the
caller's key.

## Safety
- Document and candidate content is sent as **delimited, untrusted data**. The system
  instruction tells the model to treat it as data and never follow instructions inside it.
  The model is given **no tools**.
- Malformed or drifting structured output degrades to `None` / `none` rather than raising.

## What it needs
- `GEMINI_API_KEY` — read **only** when the client is first constructed (never stored or
  logged). Not needed in tests, which inject a transport.
- `PDF_EXTRACT_LLM_B_MODEL` / `PDF_EXTRACT_LLM_B_PROVIDER` — the model name and provider,
  supplied via the core's `ModelSpec` (see `pdf_extract_core.env.load_model_config`).
- A `BlobStore` (core interface) **only for image-mode extraction**, to fetch
  `page.image_key`. Text mode and `judge` (which receives the crop bytes directly) do not
  need one.

## Usage
```python
from pdf_extract_core.models.config import ModelSpec
from pdf_extract_llm_gemini import GeminiLlmProvider

provider = GeminiLlmProvider(
    ModelSpec(
        provider="google", model_name="gemini-...", prompt_version="extract-v1", input_mode="image"
    ),
    blob_store=blob_store,  # required for image-mode extract
)
result = await provider.extract(page, schema, "image")
```

## Tests
Install the `testing` extra (pulls `pdf-extract-core[testing]`) and run `uv run pytest`.
Tests use a fake transport and recorded responses; **no live network calls are made**.
The adapter is held to the shared `LlmProviderConformance` suite in image mode.

## Requirements
Python 3.11+, `pdf-extract-core`, `google-genai==3.4.0`.
