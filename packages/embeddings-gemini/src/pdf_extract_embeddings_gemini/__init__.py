"""Gemini embedding adapter for pdf-extract.

Public surface: the vendor-neutral :class:`EmbeddingProvider` Protocol and its result
types, and the concrete :class:`GeminiEmbeddingProvider`.
"""

from pdf_extract_embeddings_gemini.env import (
    EmbeddingConfig,
    load_embedding_config,
)
from pdf_extract_embeddings_gemini.gemini import GeminiEmbeddingProvider
from pdf_extract_embeddings_gemini.interface import (
    EmbeddingProvider,
    EmbeddingResult,
    EmbeddingVersion,
)

__version__ = "0.0.0"

__all__ = [
    "EmbeddingConfig",
    "EmbeddingProvider",
    "EmbeddingResult",
    "EmbeddingVersion",
    "GeminiEmbeddingProvider",
    "__version__",
    "load_embedding_config",
]
