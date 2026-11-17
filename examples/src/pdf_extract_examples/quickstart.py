"""The README quickstart, verbatim and runnable.

Runs a one-page invoice through the whole pipeline with the shipped in-memory fakes, so it
needs no API keys and makes no network call, and prints the decision and evidence trail for
every field. This file is intentionally self-contained (it imports only ``pdf_extract_core``)
so it runs against the core wheel alone — ``pip install pdf-extract-core`` then
``python -m pdf_extract_examples.quickstart`` (or copy the body into your own script).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from pdf_extract_core import (
    AuditRecord,
    Document,
    FieldSchema,
    FieldSpec,
    FieldType,
    InvoiceParser,
    Normalization,
    Page,
    PipelineDeps,
    document_id,
    run,
)
from pdf_extract_core.testing.fakes import (
    FakeBlobStore,
    FakeLlmProvider,
    FakeOcrEngine,
    FakeRecordStore,
    FakeReviewQueue,
)
from pdf_extract_core.testing.samples import make_model_config, make_price_book

PDF_BYTES = b"%PDF-1.7\n(demo invoice)\n%%EOF"
PAGE_TEXT = "ACME Supplies\nInvoice INV-1001\nDate: 2026-03-14\nTotal: $4,250.00\n"


def build_schema() -> FieldSchema:
    """Three critical invoice fields with their normalization rules."""
    return FieldSchema(
        doc_type="invoice",
        fields=(
            FieldSpec(
                name="invoice_number",
                type=FieldType.STRING,
                description="The invoice identifier.",
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
            FieldSpec(
                name="total",
                type=FieldType.CURRENCY,
                description="The grand total.",
                normalization=Normalization.CURRENCY,
                critical=True,
            ),
            FieldSpec(
                name="invoice_date",
                type=FieldType.DATE,
                description="The issue date.",
                normalization=Normalization.ISO_DATE,
                critical=True,
            ),
        ),
    )


def build_document() -> Document:
    """One page carrying the invoice's text layer."""
    page = Page(
        page_number=1,
        image_key="demo/page-1.png",
        image_width=1700,
        image_height=2200,
        dpi=200,
        text_layer=PAGE_TEXT,
    )
    return Document(
        document_id=document_id(PDF_BYTES),
        client_id="demo",
        pdf_key="demo/original.pdf",
        pages=(page,),
        created_at=datetime.now(UTC),
    )


async def run_quickstart() -> AuditRecord:
    """Wire the fakes and run the document through the pipeline."""
    values: dict[str, str | None] = {
        "invoice_number": "INV-1001",
        "total": "$4,250.00",
        "invoice_date": "2026-03-14",
    }
    deps = PipelineDeps(
        ocr=FakeOcrEngine(),
        # Two independent voters: both replay the same values here; in production they are
        # two different model families reading the text layer and the page image.
        llm_a=FakeLlmProvider(role="llm_a", values=values),
        llm_b=FakeLlmProvider(role="llm_b", values=values),
        judge=FakeLlmProvider(role="judge"),
        blob=FakeBlobStore(),
        record=FakeRecordStore(),
        review=FakeReviewQueue(),
        pricebook=make_price_book(),
        models=make_model_config(),
        # The deterministic parser is the abstaining third voter.
        parser=InvoiceParser(),
    )
    return await run(build_document(), build_schema(), deps)


def main() -> None:
    """Run the quickstart and print each field's decision, path and grounding."""
    audit = asyncio.run(run_quickstart())
    print(f"document {audit.document_id}  client={audit.client_id}")
    for decision in audit.field_decisions:
        snippet = decision.grounding.snippet or "-"
        print(
            f"  {decision.field_name:<16} = {decision.final_value!r:<14} "
            f"[{decision.path.value}] grounded={decision.grounding.status.value} "
            f"snippet={snippet!r}"
        )
    gates = ", ".join(f"{g.gate}:{g.outcome}" for g in audit.gate_decisions)
    print(f"  gates: {gates}")


if __name__ == "__main__":
    main()
