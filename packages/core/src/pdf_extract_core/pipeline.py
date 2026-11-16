"""Stubbed pipeline orchestration producing an :class:`AuditRecord`.

This wires the five adapters together and records a complete audit trail, so a document
can be run end to end with fakes. The gate logic here is a deliberate **placeholder**:
real page triage (Phase 2), the voting decision table (Phase 3) and the constrained
judge and human fallback (Phase 4) replace the stubbed branches below. What is real now
is the shape of the trail — gate decisions, votes, grounding, per-call usage, versions.
"""

import asyncio
import uuid
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from typing import TypeVar

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import (
    ExtractResult,
    JudgeCandidate,
    LlmProvider,
    TokenUsage,
)
from pdf_extract_core.adapters.ocr import OcrEngine
from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.adapters.review import ReviewItem, ReviewQueue
from pdf_extract_core.models.audit import (
    AuditRecord,
    CallKind,
    CallUsage,
    ComponentVersion,
    GateDecision,
)
from pdf_extract_core.models.config import ModelConfig
from pdf_extract_core.models.decision import (
    DecisionPath,
    FieldDecision,
    GroundingResult,
    GroundingStatus,
)
from pdf_extract_core.models.document import Document, Page, TriageBand
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, Normalization
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.pricing import PriceBook, compute_cost
from pdf_extract_core.triage.engine import triage_text
from pdf_extract_core.versions import capture_versions

_T = TypeVar("_T")


@dataclass(frozen=True)
class PipelineDeps:
    """The adapters and configuration one pipeline run needs."""

    ocr: OcrEngine
    llm_a: LlmProvider
    llm_b: LlmProvider
    judge: LlmProvider
    blob: BlobStore
    record: RecordStore
    review: ReviewQueue
    pricebook: PriceBook
    models: ModelConfig
    pdf_library: ComponentVersion | None = None


def _now() -> datetime:
    return datetime.now(UTC)


async def _timed(coro: Awaitable[_T]) -> tuple[_T, float]:
    start = perf_counter()
    result = await coro
    return result, (perf_counter() - start) * 1000.0


def _normalize(value: str, spec: FieldSpec) -> str:
    """Stub normalization; Phase 3 implements the per-rule canonicalization."""
    if spec.normalization is Normalization.TRIM_CASEFOLD:
        return value.strip().casefold()
    return value.strip()


def _ground(value: str, page: Page) -> GroundingResult:
    """Deterministic substring grounding against the page's text (stub for Phase 3)."""
    haystacks = [page.text_layer]
    if page.ocr is not None:
        haystacks.append(page.ocr.text)
    needle = value.casefold()
    for text in haystacks:
        if needle and needle in text.casefold():
            return GroundingResult(
                status=GroundingStatus.FOUND,
                page_number=page.page_number,
                snippet=value,
                match_score=1.0,
            )
    return GroundingResult(status=GroundingStatus.NOT_FOUND)


def _vote_from_extract(
    source: VoteSource, result: ExtractResult, field: str, spec: FieldSpec, page: Page
) -> Vote:
    raw = result.values.get(field)
    if raw is None:
        return Vote.abstain(source, "model returned null for this field")
    return Vote.value(
        source,
        raw_value=raw,
        normalized_value=_normalize(raw, spec),
        snippet=result.snippets.get(field),
        page_number=page.page_number,
    )


def _usage_with_cost(usage: CallUsage, pricebook: PriceBook) -> CallUsage:
    cost, as_of = compute_cost(usage, pricebook)
    return usage.model_copy(update={"cost": cost, "price_as_of": as_of})


async def run(document: Document, schema: FieldSchema, deps: PipelineDeps) -> AuditRecord:
    """Run ``document`` through the stubbed pipeline and return its audit record."""
    started_at = _now()
    gates: list[GateDecision] = []
    usages: list[CallUsage] = []

    pages = await _ensure_ocr(document, deps, gates, usages)
    page0 = pages[0]

    mode_a = deps.models.llm_a.input_mode or "text"
    mode_b = deps.models.llm_b.input_mode or "image"
    (res_a, lat_a), (res_b, lat_b) = await asyncio.gather(
        _timed(deps.llm_a.extract(page0, schema, mode_a)),
        _timed(deps.llm_b.extract(page0, schema, mode_b)),
    )
    usages.append(_extract_usage(VoteSource.LLM_A, deps.models, res_a, lat_a, deps.pricebook))
    usages.append(_extract_usage(VoteSource.LLM_B, deps.models, res_b, lat_b, deps.pricebook))

    decisions: list[FieldDecision] = []
    for name in schema.field_names:
        spec = schema.field(name)
        votes = (
            Vote.abstain(VoteSource.PARSER, "no deterministic parser configured (stub)"),
            _vote_from_extract(VoteSource.LLM_A, res_a, name, spec, page0),
            _vote_from_extract(VoteSource.LLM_B, res_b, name, spec, page0),
        )
        decisions.append(await _decide_field(document, page0, spec, votes, deps, gates, usages))

    versions = capture_versions(
        pdf_library=deps.pdf_library,
        ocr_engine=deps.ocr.engine_version(),
        models=(
            deps.llm_a.model_version(),
            deps.llm_b.model_version(),
            deps.judge.model_version(),
        ),
    )
    await deps.record.save_document(document.model_copy(update={"pages": tuple(pages)}))
    audit = AuditRecord(
        document_id=document.document_id,
        client_id=document.client_id,
        versions=versions,
        gate_decisions=tuple(gates),
        field_decisions=tuple(decisions),
        usages=tuple(usages),
        started_at=started_at,
        finished_at=_now(),
    )
    await deps.record.save_audit_record(audit)
    return audit


async def _ensure_ocr(
    document: Document,
    deps: PipelineDeps,
    gates: list[GateDecision],
    usages: list[CallUsage],
) -> list[Page]:
    """Record a triage gate per page and OCR any non-clean page lacking OCR text.

    A page that already carries a :class:`TriageResult` (e.g. computed upstream from the
    source PDF, where structural signals are available) is respected as-is. A page that
    arrives without one is triaged here from its text layer and the result is attached so
    the band, score, signals and reason persist on the stored document.
    """
    pages = list(document.pages)
    for index, page in enumerate(pages):
        triage = page.triage or triage_text(page.text_layer)
        if page.triage is None:
            page = page.model_copy(update={"triage": triage})
            pages[index] = page
        band = triage.band
        gates.append(
            GateDecision(
                gate="triage",
                outcome=band.value,
                reason=triage.reason or f"band={band.value}",
                page_number=page.page_number,
                timestamp=_now(),
            )
        )
        if band is TriageBand.CLEAN or page.ocr is not None or page.image_key is None:
            continue
        image = await deps.blob.get(page.image_key)
        ocr_result, latency = await _timed(deps.ocr.ocr(image))
        usages.append(
            CallUsage(
                call_id=uuid.uuid4().hex,
                kind=CallKind.OCR,
                source="ocr",
                latency_ms=latency,
                timestamp=_now(),
            )
        )
        await deps.blob.put(
            f"{page.image_key}.ocr.json",
            ocr_result.model_dump_json().encode(),
            "application/json",
        )
        pages[index] = page.model_copy(update={"ocr": ocr_result})
        gates.append(
            GateDecision(
                gate="ocr",
                outcome="ran",
                reason="page not clean",
                page_number=page.page_number,
                timestamp=_now(),
            )
        )
    return pages


def _extract_usage(
    source: VoteSource,
    models: ModelConfig,
    result: ExtractResult,
    latency_ms: float,
    pricebook: PriceBook,
) -> CallUsage:
    spec = models.llm_a if source is VoteSource.LLM_A else models.llm_b
    usage = CallUsage(
        call_id=uuid.uuid4().hex,
        kind=CallKind.LLM_EXTRACT,
        source=source.value,
        model_name=spec.model_name,
        prompt_version=spec.prompt_version,
        input_tokens=result.usage.input_tokens,
        output_tokens=result.usage.output_tokens,
        cached_tokens=result.usage.cached_tokens,
        latency_ms=latency_ms,
        timestamp=_now(),
    )
    return _usage_with_cost(usage, pricebook)


async def _decide_field(
    document: Document,
    page: Page,
    spec: FieldSpec,
    votes: tuple[Vote, ...],
    deps: PipelineDeps,
    gates: list[GateDecision],
    usages: list[CallUsage],
) -> FieldDecision:
    """Placeholder accept/judge/human routing; Phases 3-4 replace this logic."""
    by_source = {v.source: v for v in votes}
    a_val = by_source[VoteSource.LLM_A].normalized_value
    b_val = by_source[VoteSource.LLM_B].normalized_value

    if a_val is not None and a_val == b_val:
        grounding = _ground(a_val, page)
        if grounding.found or not spec.critical:
            gates.append(_gate("voting", "accepted", "both LLMs agree", spec.name))
            return FieldDecision(
                field_name=spec.name,
                final_value=a_val,
                path=DecisionPath.ACCEPTED,
                grounding=grounding,
                votes=votes,
            )

    candidates = _candidates(a_val, b_val)
    if candidates:
        return await _judge_then_human(document, page, spec, votes, candidates, deps, gates, usages)

    gates.append(_gate("voting", "rejected", "no candidate values", spec.name))
    return FieldDecision(
        field_name=spec.name,
        final_value=None,
        path=DecisionPath.REJECTED,
        grounding=GroundingResult(status=GroundingStatus.NOT_FOUND),
        votes=votes,
    )


def _candidates(a_val: str | None, b_val: str | None) -> tuple[JudgeCandidate, ...]:
    seen: list[str] = []
    for value in (a_val, b_val):
        if value is not None and value not in seen:
            seen.append(value)
    return tuple(JudgeCandidate(candidate_id=uuid.uuid4().hex, value=v) for v in seen)


async def _judge_then_human(
    document: Document,
    page: Page,
    spec: FieldSpec,
    votes: tuple[Vote, ...],
    candidates: tuple[JudgeCandidate, ...],
    deps: PipelineDeps,
    gates: list[GateDecision],
    usages: list[CallUsage],
) -> FieldDecision:
    crop = await deps.blob.get(page.image_key) if page.image_key else b""
    grounding = [_ground(c.value, page) for c in candidates]
    judge_out, latency = await _timed(deps.judge.judge(candidates, crop, grounding))
    usages.append(_judge_usage(deps.models, judge_out.usage, latency, deps.pricebook))
    result = judge_out.result

    if result.chosen_value is not None:
        grounded = _ground(result.chosen_value, page)
        if grounded.found:
            gates.append(_gate("judge", "accepted", "judge pick grounded", spec.name))
            return FieldDecision(
                field_name=spec.name,
                final_value=result.chosen_value,
                path=DecisionPath.JUDGE,
                grounding=grounded,
                votes=votes,
                judge=result,
            )
        gates.append(_gate("judge", "rejected", "judge pick failed grounding", spec.name))
    else:
        gates.append(_gate("judge", "none", "judge chose none", spec.name))

    item = ReviewItem(
        item_id=f"{document.document_id}:{spec.name}",
        document_id=document.document_id,
        field_name=spec.name,
        candidates=tuple(c.value for c in candidates),
        crop_key=page.image_key,
        page_number=page.page_number,
    )
    await deps.review.enqueue(item)
    decision = await deps.review.await_decision(item.item_id)
    gates.append(_gate("review", "resolved", f"reviewer {decision.reviewer_id}", spec.name))
    grounded = (
        _ground(decision.chosen_value, page)
        if decision.chosen_value is not None
        else GroundingResult(status=GroundingStatus.NOT_FOUND)
    )
    return FieldDecision(
        field_name=spec.name,
        final_value=decision.chosen_value,
        path=DecisionPath.HUMAN,
        grounding=grounded,
        votes=votes,
        judge=result,
        review=decision,
    )


def _judge_usage(
    models: ModelConfig, usage: TokenUsage, latency_ms: float, pricebook: PriceBook
) -> CallUsage:
    call = CallUsage(
        call_id=uuid.uuid4().hex,
        kind=CallKind.LLM_JUDGE,
        source="judge",
        model_name=models.judge.model_name,
        prompt_version=models.judge.prompt_version,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cached_tokens=usage.cached_tokens,
        latency_ms=latency_ms,
        timestamp=_now(),
    )
    return _usage_with_cost(call, pricebook)


def _gate(gate: str, outcome: str, reason: str, field_name: str) -> GateDecision:
    return GateDecision(
        gate=gate, outcome=outcome, reason=reason, field_name=field_name, timestamp=_now()
    )
