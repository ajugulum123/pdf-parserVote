"""pdf-extract service API: an async HTTP service that runs the core pipeline.

The service exposes the core pipeline as a background run with a human-review
suspend/resume seam, so the TypeScript Mastra workflow can orchestrate extraction over
HTTP without reimplementing any core logic. All domain types come from
:mod:`pdf_extract_core`; this package adds only the HTTP envelope and the run registry.
"""

from pdf_extract_service.app import create_app, serve
from pdf_extract_service.models import (
    DateOrderSpec,
    FakeJudge,
    FakeVoter,
    PatternSpec,
    ProviderScript,
    RequiredFieldSpec,
    ReviewSubmission,
    RuleSetSpec,
    RunRequest,
    RunState,
    RunStatus,
    SumEqualsSpec,
    ValidationRequest,
    ValidationResponse,
)
from pdf_extract_service.runs import ReviewNotPendingError, RunManager

__all__ = [
    "DateOrderSpec",
    "FakeJudge",
    "FakeVoter",
    "PatternSpec",
    "ProviderScript",
    "RequiredFieldSpec",
    "ReviewNotPendingError",
    "ReviewSubmission",
    "RuleSetSpec",
    "RunManager",
    "RunRequest",
    "RunState",
    "RunStatus",
    "SumEqualsSpec",
    "ValidationRequest",
    "ValidationResponse",
    "create_app",
    "serve",
]
