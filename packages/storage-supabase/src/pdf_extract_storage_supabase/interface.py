"""Narrow, vendor-neutral interfaces this package depends on.

Keeping these here means ``storage-supabase`` does not import the embedding adapter
package: any object with the right method shape satisfies the Protocol structurally. The
Gemini adapter's ``embed_query`` and ``embedding_version`` match these by shape.
"""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class EmbeddingLabel(BaseModel):
    """The embedding model and version stored alongside each chunk."""

    model_config = ConfigDict(frozen=True)

    model_name: str = Field(min_length=1)
    version: str = Field(min_length=1)


@runtime_checkable
class QueryEmbedder(Protocol):
    """Embeds a query string for RAG retrieval (the retrieval half of an embedder)."""

    async def embed_query(self, text: str) -> Sequence[float]:
        """Return the embedding vector for ``text``."""
        ...
