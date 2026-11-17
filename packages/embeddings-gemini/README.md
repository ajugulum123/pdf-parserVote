# pdf-extract-embeddings-gemini

The embedding adapter for pdf-extract: turns chunk and query text into fixed-dimension
vectors with a Google Gemini embedding model. Embeddings are generated **outside** the
database during ingestion, so the store and retrieval router never import a vendor SDK.

## What it provides

- `EmbeddingProvider` — the vendor-neutral Protocol (`embedding_version`, `embed`,
  `embed_query`) and its result types (`EmbeddingResult`, `EmbeddingVersion`).
- `GeminiEmbeddingProvider` — the Gemini-backed implementation. Vectors are validated to
  the configured dimension, and the model version is recorded so re-embedding can be
  targeted.

## What it needs

Non-secret config is read from the environment by fixed names:

| Variable | Meaning |
| --- | --- |
| `PDF_EXTRACT_EMBEDDING_PROVIDER` | embedding provider, e.g. `gemini` |
| `PDF_EXTRACT_EMBEDDING_MODEL` | embedding model name |
| `PDF_EXTRACT_EMBEDDING_DIM` | vector dimension (must match the `chunks.embedding` column) |
| `GEMINI_API_KEY` | secret; read only to make live calls, never stored or logged |

The Gemini SDK (`google-genai`, pinned in the `gemini` extra) is imported lazily inside
the default client factory, so it is only required to make live calls. For tests, inject
a deterministic `embed_fn=` and no key or SDK is needed:

```python
async def fake(model, texts, dim):
    return [tuple(float(len(t) % 7) for _ in range(dim)) for t in texts]


provider = GeminiEmbeddingProvider(
    EmbeddingConfig(provider="gemini", model_name="m", dim=8), embed_fn=fake
)
```

No live network call is made in the test suite.
