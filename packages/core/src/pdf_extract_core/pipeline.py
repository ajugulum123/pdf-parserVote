"""Pipeline orchestration producing an :class:`AuditRecord`.

This wires the adapters together and records a complete audit trail. The **voting gate**
(Phase 3) is real: a deterministic parser plus two independent LLM voters are normalized,
grounded against the page, and resolved by the pure decision table, with the second voter
skipped on a clean page when the parser and the first LLM already agree. Escalations fall
through to the **judge** (Phase 4): the page region is cropped, the candidates are
anonymized and shuffled, the judge picks one or answers ``none``, and its pick is re-grounded
before acceptance (see :mod:`pdf_extract_core.judge`). Anything the judge cannot resolve —
``none``, an ungrounded pick, or (by policy) a critical field it resolved alone — goes to a
human through :mod:`pdf_extract_core.review`, and the document stays pending until the
reviewer decides. Every gate decision, vote, grounding, judge result, review decision,
per-call usage and version is recorded.
"""

import asyncio
import uuid
from collections.abc import Awaitable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import TypeVar

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.llm import (
    ExtractResult,
    LlmProvider,
    TokenUsage,
)
from pdf_extract_core.adapters.ocr import OcrEngine
from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.adapters.review import ReviewQueue
from pdf_extract_core.grounding import ground
from pdf_extract_core.judge import adjudicate, crop_page_image, select_crop_bbox
from pdf_extract_core.judge.escalate import JudgeOutcome, ReviewReason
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
from pdf_extract_core.models.schema import FieldSchema, FieldSpec
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_core.normalize import normalize
from pdf_extract_core.parsers.base import DocumentParser
from pdf_extract_core.pricing import PriceBook, compute_cost
from pdf_extract_core.review import build_review_item
from pdf_extract_core.triage.engine import triage_text
from pdf_extract_core.validation.apply import apply_validation
from pdf_extract_core.validation.rules import ValidationRuleSet
from pdf_extract_core.versions import capture_versions
from pdf_extract_core.voting.gate import FieldVotes, GatedField, gate_field
from pdf_extract_core.voting.policy import VotingPolicy
from pdf_extract_core.voting.table import VotingAction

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
    parser: DocumentParser | None = None
    policy: VotingPolicy = field(default_factory=VotingPolicy)
    ruleset: ValidationRuleSet = field(default_factory=ValidationRuleSet)


def _now() -> datetime:
    return datetime.now(UTC)


async def _timed(coro: Awaitable[_T]) -> tuple[_T, float]:
    start = perf_counter()
    result = await coro
    return result, (perf_counter() - start) * 1000.0


async def run(document: Document, schema: FieldSchema, deps: PipelineDeps) -> AuditRecord:
    """Run ``document`` through the pipeline and return its audit record."""
    started_at = _now()
    gates: list[GateDecision] = []
    usages: list[CallUsage] = []

    pages = await _ensure_ocr(document, deps, gates, usages)
    page0 = pages[0]

    parser_votes = _parser_votes(document, schema, deps)
    res_a, res_b = await _extract(page0, schema, parser_votes, deps, gates, usages)

    decisions: list[FieldDecision] = []
    for name in schema.field_names:
        spec = schema.field(name)
        field_votes = FieldVotes(
            parser=parser_votes[name],
            llm_a=_llm_vote(VoteSource.LLM_A, res_a, name, spec, page0, deps.policy),
            llm_b=(
                _llm_vote(VoteSource.LLM_B, res_b, name, spec, page0, deps.policy)
                if res_b is not None
                else None
            ),
        )
        decisions.append(await _resolve(document, page0, spec, field_votes, deps, gates, usages))

    decisions, validation_gates = await apply_validation(
        document, decisions, schema, deps.ruleset, deps.review, page_number=page0.page_number
    )
    gates.extend(validation_gates)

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


# --------------------------------------------------------------------------- #
# Extraction and voting
# --------------------------------------------------------------------------- #
def _parser_votes(document: Document, schema: FieldSchema, deps: PipelineDeps) -> dict[str, Vote]:
    """Run the deterministic parser (if any) and turn its output into per-field votes."""
    values = deps.parser.parse(document, schema) if deps.parser is not None else {}
    votes: dict[str, Vote] = {}
    for name in schema.field_names:
        raw = values.get(name)
        if raw is None:
            reason = "parser found no value" if deps.parser else "no parser configured"
            votes[name] = Vote.abstain(VoteSource.PARSER, reason)
        else:
            spec = schema.field(name)
            votes[name] = Vote.value(
                VoteSource.PARSER,
                raw_value=raw,
                normalized_value=normalize(raw, spec, deps.policy.normalization),
            )
    return votes


async def _extract(
    page: Page,
    schema: FieldSchema,
    parser_votes: dict[str, Vote],
    deps: PipelineDeps,
    gates: list[GateDecision],
    usages: list[CallUsage],
) -> tuple[ExtractResult, ExtractResult | None]:
    """Extract with LLM A and, unless skipped on a clean page, LLM B."""
    mode_a = deps.models.llm_a.input_mode or "text"
    mode_b = deps.models.llm_b.input_mode or "image"

    if _skip_eligible(page, schema, parser_votes, deps.policy):
        res_a, lat_a = await _timed(deps.llm_a.extract(page, schema, mode_a))
        usages.append(_extract_usage(VoteSource.LLM_A, deps.models, res_a, lat_a, deps.pricebook))
        if _parser_agrees_with(parser_votes, res_a, schema, deps.policy):
            gates.append(
                _gate(
                    "second_voter",
                    "skipped",
                    "clean page; parser and LLM A agree on every field",
                    None,
                    page.page_number,
                )
            )
            return res_a, None
        res_b, lat_b = await _timed(deps.llm_b.extract(page, schema, mode_b))
        usages.append(_extract_usage(VoteSource.LLM_B, deps.models, res_b, lat_b, deps.pricebook))
        return res_a, res_b

    (res_a, lat_a), (res_b, lat_b) = await asyncio.gather(
        _timed(deps.llm_a.extract(page, schema, mode_a)),
        _timed(deps.llm_b.extract(page, schema, mode_b)),
    )
    usages.append(_extract_usage(VoteSource.LLM_A, deps.models, res_a, lat_a, deps.pricebook))
    usages.append(_extract_usage(VoteSource.LLM_B, deps.models, res_b, lat_b, deps.pricebook))
    return res_a, res_b


def _skip_eligible(
    page: Page, schema: FieldSchema, parser_votes: dict[str, Vote], policy: VotingPolicy
) -> bool:
    """A clean page may skip the second voter only when the parser covers every field."""
    if not policy.skip_second_voter_on_clean:
        return False
    if page.triage is None or page.triage.band is not TriageBand.CLEAN:
        return False
    return all(not parser_votes[name].abstained for name in schema.field_names)


def _parser_agrees_with(
    parser_votes: dict[str, Vote], res_a: ExtractResult, schema: FieldSchema, policy: VotingPolicy
) -> bool:
    """True when LLM A's normalized value equals the parser's for every field."""
    for name in schema.field_names:
        raw = res_a.values.get(name)
        if raw is None:
            return False
        a_norm = normalize(raw, schema.field(name), policy.normalization)
        if a_norm != parser_votes[name].normalized_value:
            return False
    return True


def _llm_vote(
    source: VoteSource,
    result: ExtractResult,
    field_name: str,
    spec: FieldSpec,
    page: Page,
    policy: VotingPolicy,
) -> Vote:
    raw = result.values.get(field_name)
    if raw is None:
        return Vote.abstain(source, "model returned null for this field")
    return Vote.value(
        source,
        raw_value=raw,
        normalized_value=normalize(raw, spec, policy.normalization),
        snippet=result.snippets.get(field_name),
        page_number=page.page_number,
    )


async def _resolve(
    document: Document,
    page: Page,
    spec: FieldSpec,
    field_votes: FieldVotes,
    deps: PipelineDeps,
    gates: list[GateDecision],
    usages: list[CallUsage],
) -> FieldDecision:
    """Apply the voting gate; accept, reject, or escalate to the judge/human stub."""
    gated = gate_field(spec, field_votes, page, deps.policy)
    votes = _vote_tuple(field_votes)
    decision = gated.decision

    if decision.parser_outvoted:
        gates.append(
            _gate(
                "parser_outvoted",
                "flagged",
                "parser value differs from the two agreeing LLMs",
                spec.name,
                page.page_number,
            )
        )

    if decision.action is VotingAction.ACCEPT:
        gates.append(_gate("voting", "accepted", decision.reason, spec.name, page.page_number))
        for source in decision.missed:
            gates.append(
                _gate(
                    "voting",
                    "logged_miss",
                    f"{source.value} disagreed",
                    spec.name,
                    page.page_number,
                )
            )
        return FieldDecision(
            field_name=spec.name,
            final_value=decision.value,
            path=DecisionPath.ACCEPTED,
            grounding=gated.grounding,
            votes=votes,
        )

    if decision.action is VotingAction.REJECT:
        gates.append(_gate("voting", "rejected", decision.reason, spec.name, page.page_number))
        return FieldDecision(
            field_name=spec.name,
            final_value=None,
            path=DecisionPath.REJECTED,
            grounding=GroundingResult(status=GroundingStatus.NOT_FOUND),
            votes=votes,
        )

    gates.append(_gate("voting", "escalated", decision.reason, spec.name, page.page_number))
    return await _judge_then_human(document, page, spec, votes, gated, deps, gates, usages)


def _vote_tuple(field_votes: FieldVotes) -> tuple[Vote, ...]:
    votes = [field_votes.parser, field_votes.llm_a]
    if field_votes.llm_b is not None:
        votes.append(field_votes.llm_b)
    return tuple(votes)


def _raw_candidates(votes: tuple[Vote, ...]) -> tuple[str, ...]:
    """The distinct raw candidate values, deduped by normalized form, in vote order."""
    seen: set[str] = set()
    out: list[str] = []
    for vote in votes:
        if vote.raw_value is None or vote.normalized_value is None:
            continue
        if vote.normalized_value in seen:
            continue
        seen.add(vote.normalized_value)
        out.append(vote.raw_value)
    return tuple(out)


# --------------------------------------------------------------------------- #
# OCR, judge/human (Phase-4 stubs) and usage helpers
# --------------------------------------------------------------------------- #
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


async def _judge_then_human(
    document: Document,
    page: Page,
    spec: FieldSpec,
    votes: tuple[Vote, ...],
    gated: GatedField,
    deps: PipelineDeps,
    gates: list[GateDecision],
    usages: list[CallUsage],
) -> FieldDecision:
    """Constrained judge, then human review when the judge cannot resolve the field."""
    image_bytes = await deps.blob.get(page.image_key) if page.image_key else b""
    bbox = select_crop_bbox(gated.grounding_by_value.values())
    crop = crop_page_image(image_bytes, bbox, padding_px=deps.policy.judge.crop_padding_px)

    outcome = await adjudicate(
        spec=spec,
        votes=votes,
        grounding_by_value=gated.grounding_by_value,
        crop=crop,
        judge=deps.judge,
        policy=deps.policy.judge,
        ground_pick=lambda value: _ground_value(value, page, spec, deps.policy),
    )
    usages.append(_judge_usage(deps.models, outcome.usage, outcome.latency_ms, deps.pricebook))

    if not outcome.needs_review:
        gates.append(
            _gate("judge", "accepted", _accept_reason(outcome), spec.name, page.page_number)
        )
        return FieldDecision(
            field_name=spec.name,
            final_value=outcome.accepted_value,
            path=DecisionPath.JUDGE,
            grounding=outcome.grounding,
            votes=votes,
            judge=outcome.result,
        )

    reason = outcome.review_reason
    assert reason is not None  # needs_review always carries a reason
    gates.append(_gate("judge", reason.value, _review_reason(outcome), spec.name, page.page_number))
    return await _human_review(document, page, spec, votes, outcome, deps, gates)


async def _human_review(
    document: Document,
    page: Page,
    spec: FieldSpec,
    votes: tuple[Vote, ...],
    outcome: JudgeOutcome,
    deps: PipelineDeps,
    gates: list[GateDecision],
) -> FieldDecision:
    """Enqueue the field for a human, wait for the decision, and record it.

    The judge's (advisory) output is carried onto the human decision for the audit trail.
    """
    reason = outcome.review_reason
    assert reason is not None
    item = build_review_item(
        document_id=document.document_id,
        field_name=spec.name,
        candidates=_raw_candidates(votes),
        crop_key=page.image_key,
        page_number=page.page_number,
    )
    await deps.review.enqueue(item)
    decision = await deps.review.await_decision(item.item_id)
    gates.append(
        _gate(
            "review",
            "resolved",
            f"reviewer {decision.reviewer_id} ({reason.value})",
            spec.name,
            page.page_number,
        )
    )
    grounded = (
        _ground_value(decision.chosen_value, page, spec, deps.policy)
        if decision.chosen_value is not None
        else _not_found()
    )
    return FieldDecision(
        field_name=spec.name,
        final_value=decision.chosen_value,
        path=DecisionPath.HUMAN,
        grounding=grounded,
        votes=votes,
        judge=outcome.result,
        review=decision,
    )


def _accept_reason(outcome: JudgeOutcome) -> str:
    sources = ",".join(source.value for source in outcome.winning_sources)
    return f"judge pick grounded (sources: {sources})" if sources else "judge pick grounded"


def _review_reason(outcome: JudgeOutcome) -> str:
    if outcome.review_reason is ReviewReason.JUDGE_UNGROUNDED:
        return "judge pick failed grounding"
    if outcome.review_reason is ReviewReason.JUDGE_RESOLVED_CRITICAL:
        return "critical field resolved by the judge alone; human confirmation required"
    return outcome.result.reason or "judge chose none"


def _ground_value(raw: str, page: Page, spec: FieldSpec, policy: VotingPolicy) -> GroundingResult:
    return ground(
        raw,
        normalize(raw, spec, policy.normalization),
        page,
        spec,
        policy.grounding,
        policy.normalization,
    )


def _not_found() -> GroundingResult:
    return GroundingResult(status=GroundingStatus.NOT_FOUND)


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


def _usage_with_cost(usage: CallUsage, pricebook: PriceBook) -> CallUsage:
    cost, as_of = compute_cost(usage, pricebook)
    return usage.model_copy(update={"cost": cost, "price_as_of": as_of})


def _gate(
    gate: str, outcome: str, reason: str, field_name: str | None, page_number: int | None = None
) -> GateDecision:
    return GateDecision(
        gate=gate,
        outcome=outcome,
        reason=reason,
        field_name=field_name,
        page_number=page_number,
        timestamp=_now(),
    )
