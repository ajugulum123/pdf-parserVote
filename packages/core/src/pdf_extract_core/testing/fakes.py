"""In-memory fake adapters for tests, conformance suites and pipeline wiring.

These are deliberately trivial test doubles shipped in the ``testing`` module so the
core's own tests and the adapter workers can drive the pipeline without vendor SDKs.
They are NOT the shipped concrete adapters (Tesseract, Claude, Gemini, local
filesystem, SQLite, in-memory review), which parallel workers build in their own
packages against the same interfaces.
"""

from collections.abc import Sequence

from pdf_extract_core.adapters.llm import (
    ExtractResult,
    JudgeCandidate,
    JudgeOutput,
    TokenUsage,
)
from pdf_extract_core.adapters.review import ReviewItem
from pdf_extract_core.models.audit import AuditRecord, ComponentVersion, ModelVersion
from pdf_extract_core.models.config import InputMode
from pdf_extract_core.models.decision import GroundingResult, JudgeResult, ReviewDecision
from pdf_extract_core.models.document import Document, OcrResult, Page
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_core.testing import samples


class FakeBlobStore:
    """A dict-backed blob store."""

    def __init__(self) -> None:
        self._store: dict[str, bytes] = {}

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        self._store[key] = data
        return key

    async def get(self, key: str) -> bytes:
        return self._store[key]

    async def exists(self, key: str) -> bool:
        return key in self._store


class FakeOcrEngine:
    """An OCR engine that returns a canned result regardless of input."""

    def __init__(self, result: OcrResult | None = None) -> None:
        self._result = result if result is not None else samples.make_ocr_result()

    def engine_version(self) -> ComponentVersion:
        return ComponentVersion(name="fake-ocr", version="0")

    async def ocr(self, page_image: bytes) -> OcrResult:
        return self._result


class FakeLlmProvider:
    """A provider returning configured extraction values and judge picks."""

    def __init__(
        self,
        *,
        role: str = "llm_a",
        provider: str = "fake",
        model_name: str = "fake-model",
        prompt_version: str = "v1",
        values: dict[str, str | None] | None = None,
        snippets: dict[str, str] | None = None,
        usage: TokenUsage | None = None,
        judge_accepts: Sequence[str] = (),
        judge_result: JudgeResult | None = None,
    ) -> None:
        self._role = role
        self._provider = provider
        self._model_name = model_name
        self._prompt_version = prompt_version
        self._values = values or {}
        self._snippets = snippets or {}
        self._usage = usage or TokenUsage(input_tokens=1000, output_tokens=50)
        self._judge_accepts = set(judge_accepts)
        self._judge_result = judge_result

    def model_version(self) -> ModelVersion:
        return ModelVersion(
            role=self._role,
            provider=self._provider,
            model_name=self._model_name,
            prompt_version=self._prompt_version,
        )

    async def extract(
        self, page: Page, schema: FieldSchema, input_mode: InputMode
    ) -> ExtractResult:
        values = {name: self._values.get(name) for name in schema.field_names}
        snippets = {k: v for k, v in self._snippets.items() if k in schema.field_names}
        return ExtractResult(values=values, snippets=snippets, usage=self._usage)

    async def judge(
        self,
        candidates: Sequence[JudgeCandidate],
        crop: bytes,
        grounding: Sequence[GroundingResult],
    ) -> JudgeOutput:
        # An explicit result wins, so tests can drive new-value / uncited / none replies.
        if self._judge_result is not None:
            return JudgeOutput(result=self._judge_result, usage=self._usage)
        for candidate in candidates:
            if candidate.value in self._judge_accepts:
                return JudgeOutput(
                    result=JudgeResult(chosen_value=candidate.value, snippet=candidate.value),
                    usage=self._usage,
                )
        return JudgeOutput(result=JudgeResult(chosen_value=None, reason="no grounded candidate"))


class FakeRecordStore:
    """A dict-backed record store."""

    def __init__(self) -> None:
        self._documents: dict[str, Document] = {}
        self._audits: dict[str, AuditRecord] = {}

    async def save_document(self, document: Document) -> None:
        self._documents[document.document_id] = document

    async def get_document(self, document_id: str) -> Document | None:
        return self._documents.get(document_id)

    async def save_audit_record(self, record: AuditRecord) -> None:
        self._audits[record.document_id] = record

    async def get_audit_record(self, document_id: str) -> AuditRecord | None:
        return self._audits.get(document_id)


class FakeReviewQueue:
    """A review queue that returns decisions preloaded by test code."""

    def __init__(self) -> None:
        self.enqueued: list[ReviewItem] = []
        self._decisions: dict[str, ReviewDecision] = {}

    def preload(self, decision: ReviewDecision) -> None:
        """Make ``await_decision(decision.item_id)`` return ``decision``."""
        self._decisions[decision.item_id] = decision

    async def enqueue(self, item: ReviewItem) -> str:
        self.enqueued.append(item)
        return item.item_id

    async def await_decision(self, item_id: str) -> ReviewDecision:
        return self._decisions[item_id]
