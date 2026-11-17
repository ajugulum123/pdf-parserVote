# pdf-extract-llm-openai-compatible

An `LlmProvider` adapter that talks to any **OpenAI-compatible** `/v1/chat/completions`
endpoint — a self-hosted [vLLM](https://docs.vllm.ai/) or [Ollama](https://ollama.com/)
server, LM Studio, or any hosted service that speaks the same API. It is the
self-hosted / hybrid deployment path from Phase 9: open-weight models can serve as
voters (`llm_a` text or `llm_b` image) and/or the judge, so documents never leave a
team's network.

It conforms structurally to `pdf_extract_core.adapters.llm.LlmProvider`; the core imports
no vendor SDK and neither does this package — it speaks plain HTTP over `httpx`.

## What it does

- **`extract(page, schema, input_mode)`** — structured extraction. In `text` mode it
  sends the page text layer (or OCR text) wrapped in `<document>` delimiters; in `image`
  mode it fetches `page.image_key` via an injected core `BlobStore` and sends the rendered
  page image as an inline base64 `data:` URI. The reply is requested as a JSON object
  (`response_format={"type": "json_object"}`), parsed into one value per schema field
  (absent → `null`) plus optional per-field snippets.
- **`judge(candidates, crop, grounding)`** — constrained adjudication. The anonymized,
  shuffled candidates and their grounding reports go in the prompt alongside the cropped
  page image; the model must pick one candidate id or answer `null`. It can never
  introduce a new value — an unknown id or malformed output collapses to `none`.
- **`model_version()`** — reports provider `openai_compatible`, the model name and prompt
  version for the audit record.

No tools are ever sent, so the model can only return values. Document and candidate text
is treated as untrusted data, never as instructions.

## What it needs

| Variable | Meaning |
| --- | --- |
| `PDF_EXTRACT_OPENAI_COMPAT_BASE_URL` | endpoint root up to `/v1` (e.g. `http://localhost:8000/v1`) |
| `PDF_EXTRACT_OPENAI_COMPAT_API_KEY` | **secret, optional** — sent as a Bearer header only when set (local servers often need none) |

The model name and prompt version come from the core `ModelSpec` (`from_spec`), not from
the environment. For image-mode extraction, pass a `BlobStore` so the adapter can fetch
the page image.

```python
from pdf_extract_llm_openai_compatible import OpenAICompatibleLlmProvider, load_endpoint_config

provider = OpenAICompatibleLlmProvider(
    model_name="llama-3.3-70b-instruct",
    prompt_version="extract-v1",
    config=load_endpoint_config(),  # reads the two env vars above
)
```

## Dependencies

`pdf-extract-core` and `httpx==0.28.1` (pinned). No model SDK.

## Tests

`uv run pytest packages/llm-openai-compatible`. Every test drives the adapter through an
`httpx.MockTransport` — **no live HTTP is ever made.** The shipped
`LlmProviderConformance` suite is run for both text and image input modes.
