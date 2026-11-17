"""Tests for the minimal Gmail-to-pipeline example."""

from __future__ import annotations

import asyncio

from pdf_extract_core import DecisionPath, document_id
from pdf_extract_examples import gmail_pipeline


def test_gmail_handoff_feeds_pipeline_and_extracts() -> None:
    audit = asyncio.run(gmail_pipeline.run_gmail_to_pipeline())
    by_name = {d.field_name: d for d in audit.field_decisions}

    assert set(by_name) == {"invoice_number", "total", "invoice_date", "vendor"}
    for decision in by_name.values():
        assert decision.path is DecisionPath.ACCEPTED


def test_document_id_is_the_attachment_content_hash() -> None:
    audit = asyncio.run(gmail_pipeline.run_gmail_to_pipeline())
    assert audit.document_id == document_id(gmail_pipeline.ATTACHMENT_BYTES)
    assert audit.client_id == gmail_pipeline.CLIENT_ID


def test_gmail_main_prints(capsys) -> None:  # type: ignore[no-untyped-def]
    gmail_pipeline.main()
    out = capsys.readouterr().out
    assert "ingested document" in out
    assert "invoice_number" in out
