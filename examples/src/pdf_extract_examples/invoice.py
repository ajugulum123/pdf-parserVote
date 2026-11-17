"""Invoice example: the deterministic parser as an abstaining third voter.

A one-page invoice runs through the pipeline with the shipped ``InvoiceParser`` extracting
``invoice_number``, ``total`` and ``invoice_date`` deterministically, alongside the two LLM
voters. The non-critical ``vendor`` field has no parser rule, so the parser abstains and the
two LLM voters carry it — showing the abstaining-voter design the README describes.
"""

from __future__ import annotations

import asyncio

from pdf_extract_core import (
    AuditRecord,
    FieldSchema,
    FieldSpec,
    FieldType,
    InvoiceParser,
    Normalization,
    run,
)
from pdf_extract_examples._wiring import make_deps, seed_page_images, single_page_document

PDF_BYTES = b"%PDF-1.7\n(invoice example)\n%%EOF"
PAGE_TEXT = (
    "Globex Corporation\n"
    "Invoice INV-2048\n"
    "Issue date: 2026-05-02\n"
    "Line items ............ $12,900.00\n"
    "Tax .................... $1,100.00\n"
    "Total due: $14,000.00\n"
)


def build_schema() -> FieldSchema:
    """Invoice fields; ``vendor`` is non-critical and has no parser rule."""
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
                description="The grand total due.",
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
            FieldSpec(
                name="vendor",
                type=FieldType.STRING,
                description="The issuing company name.",
                normalization=Normalization.TRIM_CASEFOLD,
                critical=False,
            ),
        ),
    )


async def run_invoice() -> AuditRecord:
    """Run the invoice document and return its audit record."""
    values: dict[str, str | None] = {
        "invoice_number": "INV-2048",
        "total": "$14,000.00",
        "invoice_date": "2026-05-02",
        "vendor": "Globex Corporation",
    }
    deps = make_deps(values_a=values, values_b=values, parser=InvoiceParser())
    document = single_page_document(PAGE_TEXT, client_id="globex", pdf_bytes=PDF_BYTES)
    await seed_page_images(deps.blob, document)
    return await run(document, build_schema(), deps)


def main() -> None:
    """Print each field decision and the voters behind it."""
    audit = asyncio.run(run_invoice())
    for decision in audit.field_decisions:
        sources = ", ".join(f"{v.source.value}={v.raw_value}" for v in decision.votes)
        print(f"{decision.field_name:<16} = {decision.final_value!r:<22} [{decision.path.value}]")
        print(f"                   votes: {sources}")


if __name__ == "__main__":
    main()
