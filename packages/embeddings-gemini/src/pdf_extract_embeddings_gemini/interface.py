"""The embedding provider adapter interface.

Embeddings are generated outside the database during ingestion, behind an adapter, so
the store and the retrieval router never import a vendor SDK. This Protocol is the shape
every embedding adapter conforms to structurally; the first concrete adapter is Gemini
(:mod:`pdf_extract_embeddings_gemini.gemini`). Embedding is network I/O, so :meth:`embed`
and :meth:`embed_query` are async.

The interface lives here rather than in ``pdf_extract_core`` because the core only defines
the five pipeline adapters (OCR, LLM, blob, record, review); the brief reuses the core
RecordStore/BlobStore conformance suites but leaves embeddings to this package.
"""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class EmbeddingVersion(BaseModel):
    """Which model produced an embedding, for targeted re-embedding later.

    ``dim`` is the vector dimension; it is recorded with every stored chunk so a schema's
    ``vector(<dim>)`` column and the configured model stay in lockstep.
    """

    model_config = ConfigDict(frozen=True)

    provider: str = Field(min_length=1)
    model_name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    dim: int = Field(gt=0)


class EmbeddingResult(BaseModel):
    """One embedding vector per input text, plus the model version behind them."""

    model_config = ConfigDict(frozen=True)

    vectors: tuple[tuple[float, ...], ...]
    version: EmbeddingVersion


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Turns text into fixed-dimension vectors; a query helper for retrieval."""

    def embedding_version(self) -> EmbeddingVersion:
        """Return the provider/model/version/dim recorded with each stored chunk."""
        ...

    async def embed(self, texts: Sequence[str]) -> EmbeddingResult:
        """Embed each text; the result has one vector per input, each of length ``dim``."""
        ...

    async def embed_query(self, text: str) -> tuple[float, ...]:
        """Embed a single query string and return its vector."""
        ...
