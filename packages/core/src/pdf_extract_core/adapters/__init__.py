"""Adapter interfaces: everything provider-specific sits behind these Protocols.

The core defines the shapes; concrete adapters live in their own packages and conform
structurally, so the core imports no vendor SDK.
"""

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import (
    ExtractResult,
    JudgeCandidate,
    JudgeOutput,
    LlmProvider,
    TokenUsage,
)
from pdf_extract_core.adapters.ocr import OcrEngine
from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.adapters.review import ReviewItem, ReviewQueue

__all__ = [
    "BlobStore",
    "ExtractResult",
    "JudgeCandidate",
    "JudgeOutput",
    "LlmProvider",
    "OcrEngine",
    "RecordStore",
    "ReviewItem",
    "ReviewQueue",
    "TokenUsage",
]
