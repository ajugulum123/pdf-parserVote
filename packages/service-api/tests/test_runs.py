"""Direct ``RunManager`` tests for states the HTTP flow does not reach as easily:

a run that fails inside the pipeline, and in-run Phase-5 validation routing a field to
review (so validation failures suspend and resume through the same seam as a judge
escalation).
"""

import asyncio
from datetime import UTC, datetime

import support

from pdf_extract_core import Document, Page, TriageBand, TriageResult
from pdf_extract_core.testing import samples
from pdf_extract_service.models import RunRequest, RunStatus
from pdf_extract_service.runs import RunManager


def _request(payload: dict[str, object]) -> RunRequest:
    # Built via model_validate so the wire-shaped ``schema`` alias is used (matching the
    # HTTP contract) rather than the Python field name.
    return RunRequest.model_validate(payload)


def test_run_fails_when_a_blob_is_missing() -> None:
    async def check() -> None:
        # A non-clean page with an image key but no seeded blob makes OCR fetch a missing
        # blob, so the pipeline task raises and the run reports failed.
        page = Page(
            page_number=1,
            image_key="missing-image",
            image_width=1700,
            image_height=2200,
            dpi=200,
            text_layer="",
            triage=TriageResult(band=TriageBand.MESSY, score=0.9, reason="messy"),
        )
        document = Document(
            document_id=samples.sample_document_id(),
            client_id="client-acme",
            pages=(page,),
            created_at=datetime(2026, 1, 15, tzinfo=UTC),
        )
        request = _request(
            {"document": document, "schema": support.single_field_schema(), "providers": {}}
        )
        manager = RunManager()
        state = await manager.start(request)
        assert state.status is RunStatus.FAILED
        assert state.error is not None and "KeyError" in state.error

    asyncio.run(check())


def test_in_run_validation_routes_field_to_review() -> None:
    async def check() -> None:
        request = _request(
            {
                "document": support.document("ACME Invoice invoice_id BAD-1 end"),
                "schema": support.single_field_schema("invoice_id"),
                "providers": {
                    "llm_a": {"values": {"invoice_id": "BAD-1"}},
                    "llm_b": {"values": {"invoice_id": "BAD-1"}},
                },
                "ruleset": {
                    "by_doc_type": {
                        "invoice": [
                            {"kind": "pattern", "field": "invoice_id", "pattern": r"INV-\d+"}
                        ]
                    }
                },
            }
        )
        manager = RunManager()
        state = await manager.start(request)

        # The value is accepted by voting, then the pattern rule fails and routes it to a
        # human: the run suspends on a validation review item.
        assert state.status is RunStatus.AWAITING_REVIEW
        assert len(state.pending_reviews) == 1
        item = state.pending_reviews[0]
        assert item.field_name == "invoice_id"
        assert "validation" in item.item_id

        resumed = await manager.submit_review(
            state.run_id,
            item_id=item.item_id,
            chosen_value="INV-7",
            reviewer_id="sam",
            note="corrected to a valid id",
        )
        assert resumed is not None
        assert resumed.status is RunStatus.COMPLETED
        assert resumed.audit is not None
        decision = {d.field_name: d for d in resumed.audit.field_decisions}["invoice_id"]
        assert decision.path.value == "human"
        assert decision.final_value == "INV-7"

    asyncio.run(check())
