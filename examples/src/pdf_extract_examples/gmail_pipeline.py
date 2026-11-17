"""Minimal Gmail-to-pipeline example.

Shows the one boundary between Gmail intake and the core: an accepted PDF's bytes are handed
off with :func:`pdf_extract_ingest_gmail.handoff_pdf`, which stores them in the ``BlobStore``
and creates the ``Document`` in the ``RecordStore`` (no pages yet). Page rendering and triage
are the core's job; here we attach one prepared page (standing in for that rendering step) and
run the document through the pipeline. Intake reimplements no pipeline logic — it only decides
what to admit and hands the bytes over. The real Gmail client, SPF/DKIM/DMARC checks and
attachment isolation live in ``pdf-extract-ingest-gmail``; this example needs no mailbox.
"""

from __future__ import annotations

import asyncio

from pdf_extract_core import (
    AuditRecord,
    InvoiceParser,
    Page,
    run,
)
from pdf_extract_examples._wiring import make_deps, seed_page_images
from pdf_extract_examples.invoice import PAGE_TEXT, build_schema
from pdf_extract_ingest_gmail import handoff_pdf

# A tiny stand-in for a PDF that arrived as an email attachment.
ATTACHMENT_BYTES = b"%PDF-1.7\n(invoice from invoices@ mailbox)\n%%EOF"
CLIENT_ID = "globex"


async def run_gmail_to_pipeline() -> AuditRecord:
    """Hand an accepted attachment off to the core, then run the pipeline over it."""
    values: dict[str, str | None] = {
        "invoice_number": "INV-2048",
        "total": "$14,000.00",
        "invoice_date": "2026-05-02",
        "vendor": "Globex Corporation",
    }
    deps = make_deps(values_a=values, values_b=values, parser=InvoiceParser())

    # 1. Intake → core: store the bytes and create the Document (it has no pages yet).
    document = await handoff_pdf(ATTACHMENT_BYTES, CLIENT_ID, blob=deps.blob, record=deps.record)

    # 2. The core renders and triages pages from the stored PDF. We stand in for that step
    #    by attaching one page carrying the invoice's text layer, then run the pipeline.
    document = document.model_copy(update={"pages": (_prepared_page(),)})
    await seed_page_images(deps.blob, document)
    return await run(document, build_schema(), deps)


def _prepared_page() -> Page:
    """Build the single page the core would render from the handed-off PDF."""
    return Page(
        page_number=1,
        image_key=f"{CLIENT_ID}/page-1.png",
        image_width=1700,
        image_height=2200,
        dpi=200,
        text_layer=PAGE_TEXT,
    )


def main() -> None:
    """Hand off an attachment and print the resulting field decisions."""
    audit = asyncio.run(run_gmail_to_pipeline())
    print(f"ingested document {audit.document_id}")
    for decision in audit.field_decisions:
        print(f"  {decision.field_name:<16} = {decision.final_value!r} [{decision.path.value}]")


if __name__ == "__main__":
    main()
