"""Draw a periodic audit sample for hand-checking the pipeline's silent decisions.

Two populations never surface in the headline metrics, so they are sampled here for a
human to spot-check:

* **pages that passed every gate** — triaged ``clean`` in a document where every field was
  accepted outright. A false ``clean`` (a plausible-but-wrong text layer) produces a
  confident wrong value with no escalation, so it shows up in no error rate unless sampled.
* **fields the judge resolved** — accepted on the judge's pick alone. Sampling them checks
  the judge against the page by hand.

Sampling is deterministic given a seed, so an audit run is reproducible.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from typing import TypeVar

from pydantic import BaseModel, ConfigDict

from pdf_extract_core.models.audit import AuditRecord
from pdf_extract_core.models.decision import DecisionPath

DEFAULT_MAX_PAGES = 10
DEFAULT_MAX_JUDGE_FIELDS = 10

_T = TypeVar("_T")


class GatePassPage(BaseModel):
    """A page that was triaged clean in a document whose fields were all accepted."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    page_number: int


class JudgeField(BaseModel):
    """A field whose final value came from the judge alone."""

    model_config = ConfigDict(frozen=True)

    document_id: str
    field_name: str
    chosen_value: str | None


class AuditSample(BaseModel):
    """A reproducible hand-check sample plus the population sizes it was drawn from."""

    model_config = ConfigDict(frozen=True)

    seed: int
    pages: tuple[GatePassPage, ...]
    judge_fields: tuple[JudgeField, ...]
    total_gate_pass_pages: int
    total_judge_fields: int


def _all_accepted(record: AuditRecord) -> bool:
    return all(fd.path is DecisionPath.ACCEPTED for fd in record.field_decisions)


def _gate_pass_pages(record: AuditRecord) -> list[GatePassPage]:
    """Clean-triaged pages in a document with no escalated or rejected field."""
    if not _all_accepted(record):
        return []
    return [
        GatePassPage(document_id=record.document_id, page_number=gate.page_number or 0)
        for gate in record.gate_decisions
        if gate.gate == "triage" and gate.outcome == "clean"
    ]


def _judge_fields(record: AuditRecord) -> list[JudgeField]:
    return [
        JudgeField(
            document_id=record.document_id,
            field_name=fd.field_name,
            chosen_value=fd.final_value,
        )
        for fd in record.field_decisions
        if fd.path is DecisionPath.JUDGE
    ]


def _sample(items: list[_T], k: int, rng: random.Random) -> tuple[_T, ...]:
    if k >= len(items):
        return tuple(items)
    return tuple(rng.sample(items, k))


def sample_audit(
    records: Sequence[AuditRecord],
    *,
    seed: int = 0,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_judge_fields: int = DEFAULT_MAX_JUDGE_FIELDS,
) -> AuditSample:
    """Randomly (but reproducibly) sample gate-passed pages and judge-resolved fields."""
    pages: list[GatePassPage] = []
    judge_fields: list[JudgeField] = []
    for record in records:
        pages.extend(_gate_pass_pages(record))
        judge_fields.extend(_judge_fields(record))
    rng = random.Random(seed)
    return AuditSample(
        seed=seed,
        pages=_sample(pages, max_pages, rng),
        judge_fields=_sample(judge_fields, max_judge_fields, rng),
        total_gate_pass_pages=len(pages),
        total_judge_fields=len(judge_fields),
    )
