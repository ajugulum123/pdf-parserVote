"""Core domain types for the PDF-extraction pipeline."""

from pdf_extract_core.models.audit import (
    AuditRecord,
    CallKind,
    CallUsage,
    ComponentVersion,
    GateDecision,
    ModelVersion,
    VersionInfo,
)
from pdf_extract_core.models.config import (
    InputMode,
    ModelConfig,
    ModelRole,
    ModelSpec,
)
from pdf_extract_core.models.decision import (
    DecisionPath,
    FieldDecision,
    GroundingResult,
    GroundingStatus,
    JudgeResult,
    ReviewDecision,
)
from pdf_extract_core.models.document import (
    Document,
    OcrResult,
    OcrWord,
    Page,
    TriageBand,
    TriageResult,
    document_id,
)
from pdf_extract_core.models.geometry import BoundingBox, CoordSpace
from pdf_extract_core.models.schema import (
    FieldSchema,
    FieldSpec,
    FieldType,
    Normalization,
)
from pdf_extract_core.models.vote import Vote, VoteSource

__all__ = [
    "AuditRecord",
    "BoundingBox",
    "CallKind",
    "CallUsage",
    "ComponentVersion",
    "CoordSpace",
    "DecisionPath",
    "Document",
    "FieldDecision",
    "FieldSchema",
    "FieldSpec",
    "FieldType",
    "GateDecision",
    "GroundingResult",
    "GroundingStatus",
    "InputMode",
    "JudgeResult",
    "ModelConfig",
    "ModelRole",
    "ModelSpec",
    "ModelVersion",
    "Normalization",
    "OcrResult",
    "OcrWord",
    "Page",
    "ReviewDecision",
    "TriageBand",
    "TriageResult",
    "VersionInfo",
    "Vote",
    "VoteSource",
    "document_id",
]
