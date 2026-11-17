"""Postgres :class:`~pdf_extract_core.adapters.record.RecordStore` for Supabase.

Persists core :class:`Document` and :class:`AuditRecord` values into the normalized
schema from the migrations, so the audit trail is queryable as real tables (votes, judge
results, gate decisions, human corrections, call usages) rather than opaque blobs. Only
genuinely nested evidence (bounding boxes, grounding, version metadata) is kept as JSONB.

The store is bound to one ``client_id`` at construction — the app binds one client per
session — and every statement runs in a transaction that sets ``app.current_client_id``,
so row-level security isolates it to that client. Reconstruction is faithful: what goes
in comes back equal.
"""

import json
from datetime import UTC, datetime
from typing import Any

import asyncpg

from pdf_extract_core.models.audit import (
    AuditRecord,
    CallKind,
    CallUsage,
    GateDecision,
    VersionInfo,
)
from pdf_extract_core.models.decision import (
    DecisionPath,
    FieldDecision,
    GroundingResult,
    JudgeResult,
    ReviewDecision,
)
from pdf_extract_core.models.document import Document, Page
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.models.vote import Vote, VoteSource
from pdf_extract_storage_supabase.db import Database
from pdf_extract_storage_supabase.models import ExtractedSummary, SourceEmail


def _dumps(value: Any) -> str:
    """JSON-encode a Pydantic-dumped value for a jsonb bind parameter."""
    return json.dumps(value)


class PostgresRecordStore:
    """RecordStore over Postgres, bound to one client for row-level security."""

    def __init__(self, database: Database, client_id: str) -> None:
        self._db = database
        self._client_id = client_id

    # ----------------------------------------------------------------- documents
    async def save_document(self, document: Document) -> None:
        """Upsert a document (by content-hash id). Its ``client_id`` must match the store."""
        if document.client_id != self._client_id:
            raise ValueError(
                f"document client {document.client_id!r} does not match store client "
                f"{self._client_id!r}"
            )
        pages_json = _dumps([page.model_dump(mode="json") for page in document.pages])
        async with self._db.client_tx(self._client_id) as conn:
            await conn.execute(
                """
                INSERT INTO documents (document_id, client_id, pdf_key, created_at, pages)
                VALUES ($1, $2, $3, $4, $5::jsonb)
                ON CONFLICT (document_id) DO UPDATE SET
                    pdf_key = EXCLUDED.pdf_key,
                    pages = EXCLUDED.pages
                """,
                document.document_id,
                document.client_id,
                document.pdf_key,
                document.created_at,
                pages_json,
            )

    async def get_document(self, document_id: str) -> Document | None:
        """Return the stored document for this client, or ``None``."""
        async with self._db.client_tx(self._client_id) as conn:
            row = await conn.fetchrow(
                "SELECT document_id, client_id, pdf_key, created_at, pages "
                "FROM documents WHERE document_id = $1",
                document_id,
            )
        if row is None:
            return None
        pages = tuple(Page.model_validate(p) for p in json.loads(row["pages"]))
        return Document(
            document_id=row["document_id"],
            client_id=row["client_id"],
            pdf_key=row["pdf_key"],
            pages=pages,
            created_at=row["created_at"],
        )

    async def set_document_metadata(
        self,
        document_id: str,
        *,
        status: str | None = None,
        summary: ExtractedSummary | None = None,
        source_email: SourceEmail | None = None,
        processed_at: datetime | None = None,
    ) -> None:
        """Fill the denormalized business/provenance columns after extraction."""
        summary = summary or ExtractedSummary()
        source_email = source_email or SourceEmail()
        async with self._db.client_tx(self._client_id) as conn:
            await conn.execute(
                """
                UPDATE documents SET
                    status = COALESCE($2, status),
                    document_type = COALESCE($3, document_type),
                    vendor = COALESCE($4, vendor),
                    issue_date = COALESCE($5, issue_date),
                    due_date = COALESCE($6, due_date),
                    total_amount = COALESCE($7, total_amount),
                    currency = COALESCE($8, currency),
                    source_sender = COALESCE($9, source_sender),
                    source_domain = COALESCE($10, source_domain),
                    source_message_id = COALESCE($11, source_message_id),
                    source_spf = COALESCE($12, source_spf),
                    source_dkim = COALESCE($13, source_dkim),
                    source_dmarc = COALESCE($14, source_dmarc),
                    processed_at = COALESCE($15, processed_at)
                WHERE document_id = $1
                """,
                document_id,
                status,
                summary.document_type,
                summary.vendor,
                summary.issue_date,
                summary.due_date,
                summary.total_amount,
                summary.currency,
                source_email.sender,
                source_email.domain,
                source_email.message_id,
                source_email.spf,
                source_email.dkim,
                source_email.dmarc,
                processed_at,
            )

    async def delete_document(self, document_id: str) -> None:
        """Delete a document; child audit rows and chunks cascade via FK."""
        async with self._db.client_tx(self._client_id) as conn:
            await conn.execute("DELETE FROM documents WHERE document_id = $1", document_id)

    # -------------------------------------------------------------- audit records
    async def save_audit_record(self, record: AuditRecord) -> None:
        """Persist a document's full audit trail atomically (upsert by document id)."""
        if record.client_id != self._client_id:
            raise ValueError(
                f"audit client {record.client_id!r} does not match store client {self._client_id!r}"
            )
        doc_id = record.document_id
        async with self._db.client_tx(self._client_id) as conn:
            # An audit record implies its document; ensure a stub row for the FK/cascade.
            await conn.execute(
                """
                INSERT INTO documents (document_id, client_id, created_at)
                VALUES ($1, $2, $3)
                ON CONFLICT (document_id) DO NOTHING
                """,
                doc_id,
                self._client_id,
                datetime.now(tz=UTC),
            )
            await conn.execute(
                """
                INSERT INTO audit_records
                    (document_id, client_id, versions, started_at, finished_at)
                VALUES ($1, $2, $3::jsonb, $4, $5)
                ON CONFLICT (document_id) DO UPDATE SET
                    versions = EXCLUDED.versions,
                    started_at = EXCLUDED.started_at,
                    finished_at = EXCLUDED.finished_at
                """,
                doc_id,
                self._client_id,
                _dumps(record.versions.model_dump(mode="json")),
                record.started_at,
                record.finished_at,
            )
            # Replace child rows wholesale so a re-save is idempotent.
            for table in (
                "gate_decisions",
                "field_decisions",
                "votes",
                "judge_results",
                "human_corrections",
                "call_usages",
            ):
                await conn.execute(f"DELETE FROM {table} WHERE document_id = $1", doc_id)
            await self._insert_gate_decisions(conn, doc_id, record.gate_decisions)
            await self._insert_field_decisions(conn, doc_id, record.field_decisions)
            await self._insert_usages(conn, doc_id, record.usages)

    async def _insert_gate_decisions(
        self, conn: asyncpg.Connection, doc_id: str, gates: tuple[GateDecision, ...]
    ) -> None:
        for ordinal, gate in enumerate(gates):
            await conn.execute(
                """
                INSERT INTO gate_decisions
                    (document_id, client_id, ordinal, gate, outcome, reason, field_name,
                     page_number, ts)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
                """,
                doc_id,
                self._client_id,
                ordinal,
                gate.gate,
                gate.outcome,
                gate.reason,
                gate.field_name,
                gate.page_number,
                gate.timestamp,
            )

    async def _insert_field_decisions(
        self, conn: asyncpg.Connection, doc_id: str, decisions: tuple[FieldDecision, ...]
    ) -> None:
        for ordinal, decision in enumerate(decisions):
            await conn.execute(
                """
                INSERT INTO field_decisions
                    (document_id, client_id, ordinal, field_name, final_value, path, grounding)
                VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb)
                """,
                doc_id,
                self._client_id,
                ordinal,
                decision.field_name,
                decision.final_value,
                decision.path.value,
                _dumps(decision.grounding.model_dump(mode="json")),
            )
            for vote_ordinal, vote in enumerate(decision.votes):
                await conn.execute(
                    """
                    INSERT INTO votes
                        (document_id, client_id, field_name, ordinal, source, abstained,
                         raw_value, normalized_value, abstain_reason, snippet, page_number)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
                    """,
                    doc_id,
                    self._client_id,
                    decision.field_name,
                    vote_ordinal,
                    vote.source.value,
                    vote.abstained,
                    vote.raw_value,
                    vote.normalized_value,
                    vote.abstain_reason,
                    vote.snippet,
                    vote.page_number,
                )
            if decision.judge is not None:
                judge = decision.judge
                await conn.execute(
                    """
                    INSERT INTO judge_results
                        (document_id, client_id, field_name, chosen_value, snippet,
                         page_number, bbox, reason)
                    VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8)
                    """,
                    doc_id,
                    self._client_id,
                    decision.field_name,
                    judge.chosen_value,
                    judge.snippet,
                    judge.page_number,
                    _dumps(judge.bbox.model_dump(mode="json")) if judge.bbox else None,
                    judge.reason,
                )
            if decision.review is not None:
                review = decision.review
                await conn.execute(
                    """
                    INSERT INTO human_corrections
                        (document_id, client_id, field_name, item_id, reviewer_id,
                         chosen_value, decided_at, note)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                    """,
                    doc_id,
                    self._client_id,
                    decision.field_name,
                    review.item_id,
                    review.reviewer_id,
                    review.chosen_value,
                    review.decided_at,
                    review.note,
                )

    async def _insert_usages(
        self, conn: asyncpg.Connection, doc_id: str, usages: tuple[CallUsage, ...]
    ) -> None:
        for ordinal, usage in enumerate(usages):
            await conn.execute(
                """
                INSERT INTO call_usages
                    (document_id, client_id, ordinal, call_id, kind, source, model_name,
                     prompt_version, input_tokens, output_tokens, cached_tokens,
                     latency_ms, ts, cost, price_as_of)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
                """,
                doc_id,
                self._client_id,
                ordinal,
                usage.call_id,
                usage.kind.value,
                usage.source,
                usage.model_name,
                usage.prompt_version,
                usage.input_tokens,
                usage.output_tokens,
                usage.cached_tokens,
                usage.latency_ms,
                usage.timestamp,
                usage.cost,
                usage.price_as_of,
            )

    async def get_audit_record(self, document_id: str) -> AuditRecord | None:
        """Reconstruct a document's audit record from the normalized tables."""
        async with self._db.client_tx(self._client_id) as conn:
            parent = await conn.fetchrow(
                "SELECT client_id, versions, started_at, finished_at "
                "FROM audit_records WHERE document_id = $1",
                document_id,
            )
            if parent is None:
                return None
            gate_rows = await conn.fetch(
                "SELECT * FROM gate_decisions WHERE document_id = $1 ORDER BY ordinal",
                document_id,
            )
            field_rows = await conn.fetch(
                "SELECT * FROM field_decisions WHERE document_id = $1 ORDER BY ordinal",
                document_id,
            )
            vote_rows = await conn.fetch(
                "SELECT * FROM votes WHERE document_id = $1 ORDER BY field_name, ordinal",
                document_id,
            )
            judge_rows = await conn.fetch(
                "SELECT * FROM judge_results WHERE document_id = $1", document_id
            )
            review_rows = await conn.fetch(
                "SELECT * FROM human_corrections WHERE document_id = $1", document_id
            )
            usage_rows = await conn.fetch(
                "SELECT * FROM call_usages WHERE document_id = $1 ORDER BY ordinal",
                document_id,
            )

        votes_by_field: dict[str, list[Vote]] = {}
        for row in vote_rows:
            votes_by_field.setdefault(row["field_name"], []).append(_row_to_vote(row))
        judge_by_field = {row["field_name"]: _row_to_judge(row) for row in judge_rows}
        review_by_field = {row["field_name"]: _row_to_review(row) for row in review_rows}

        field_decisions = tuple(
            FieldDecision(
                field_name=row["field_name"],
                final_value=row["final_value"],
                path=DecisionPath(row["path"]),
                grounding=GroundingResult.model_validate(json.loads(row["grounding"])),
                votes=tuple(votes_by_field.get(row["field_name"], ())),
                judge=judge_by_field.get(row["field_name"]),
                review=review_by_field.get(row["field_name"]),
            )
            for row in field_rows
        )
        return AuditRecord(
            document_id=document_id,
            client_id=parent["client_id"],
            versions=VersionInfo.model_validate(json.loads(parent["versions"])),
            gate_decisions=tuple(_row_to_gate(row) for row in gate_rows),
            field_decisions=field_decisions,
            usages=tuple(_row_to_usage(row) for row in usage_rows),
            started_at=parent["started_at"],
            finished_at=parent["finished_at"],
        )


def _row_to_vote(row: asyncpg.Record) -> Vote:
    return Vote(
        source=VoteSource(row["source"]),
        abstained=row["abstained"],
        raw_value=row["raw_value"],
        normalized_value=row["normalized_value"],
        abstain_reason=row["abstain_reason"],
        snippet=row["snippet"],
        page_number=row["page_number"],
    )


def _row_to_judge(row: asyncpg.Record) -> JudgeResult:
    bbox = BoundingBox.model_validate(json.loads(row["bbox"])) if row["bbox"] else None
    return JudgeResult(
        chosen_value=row["chosen_value"],
        snippet=row["snippet"],
        page_number=row["page_number"],
        bbox=bbox,
        reason=row["reason"],
    )


def _row_to_review(row: asyncpg.Record) -> ReviewDecision:
    return ReviewDecision(
        item_id=row["item_id"],
        reviewer_id=row["reviewer_id"],
        chosen_value=row["chosen_value"],
        decided_at=row["decided_at"],
        note=row["note"],
    )


def _row_to_gate(row: asyncpg.Record) -> GateDecision:
    return GateDecision(
        gate=row["gate"],
        outcome=row["outcome"],
        reason=row["reason"],
        field_name=row["field_name"],
        page_number=row["page_number"],
        timestamp=row["ts"],
    )


def _row_to_usage(row: asyncpg.Record) -> CallUsage:
    return CallUsage(
        call_id=row["call_id"],
        kind=CallKind(row["kind"]),
        source=row["source"],
        model_name=row["model_name"],
        prompt_version=row["prompt_version"],
        input_tokens=row["input_tokens"],
        output_tokens=row["output_tokens"],
        cached_tokens=row["cached_tokens"],
        latency_ms=row["latency_ms"],
        timestamp=row["ts"],
        cost=row["cost"],
        price_as_of=row["price_as_of"],
    )
