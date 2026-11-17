"""Contract example: no deterministic parser, with a judge escalation.

A one-page master services agreement runs through the pipeline with no document parser
(the parser abstains on every field), so the two LLM voters carry it. They agree on the
parties, the effective date and the term, which are grounded and accepted; they disagree on
``governing_law`` — both candidates appear on the page, so the field escalates to the
constrained judge, which picks the grounded value. This shows the judge path the README
describes without any live model call.
"""

from __future__ import annotations

import asyncio

from pdf_extract_core import (
    AuditRecord,
    FieldSchema,
    FieldSpec,
    FieldType,
    Normalization,
    run,
)
from pdf_extract_examples._wiring import make_deps, seed_page_images, single_page_document

PDF_BYTES = b"%PDF-1.7\n(contract example)\n%%EOF"
PAGE_TEXT = (
    "MASTER SERVICES AGREEMENT\n"
    "Between Acme Industries LLC and Beta Retail Inc.\n"
    "Effective date: 2026-07-01\n"
    "Initial term: 24 months\n"
    "Governing law: Delaware. The parties submit to the courts of New York for enforcement.\n"
)


def build_schema() -> FieldSchema:
    """Contract fields; every one is carried by the two LLM voters (no parser)."""
    return FieldSchema(
        doc_type="contract",
        fields=(
            FieldSpec(
                name="party_a",
                type=FieldType.STRING,
                description="The first contracting party.",
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
            FieldSpec(
                name="party_b",
                type=FieldType.STRING,
                description="The second contracting party.",
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
            FieldSpec(
                name="effective_date",
                type=FieldType.DATE,
                description="The date the agreement takes effect.",
                normalization=Normalization.ISO_DATE,
                critical=True,
            ),
            FieldSpec(
                name="term_months",
                type=FieldType.INTEGER,
                description="The initial term in months.",
                normalization=Normalization.NUMBER,
                critical=False,
            ),
            FieldSpec(
                name="governing_law",
                type=FieldType.STRING,
                description="The governing-law jurisdiction.",
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
        ),
    )


async def run_contract() -> AuditRecord:
    """Run the contract document; ``governing_law`` escalates to the judge."""
    agreed: dict[str, str | None] = {
        "party_a": "Acme Industries LLC",
        "party_b": "Beta Retail Inc",
        "effective_date": "2026-07-01",
        "term_months": "24",
    }
    values_a: dict[str, str | None] = {**agreed, "governing_law": "Delaware"}
    values_b: dict[str, str | None] = {**agreed, "governing_law": "New York"}
    deps = make_deps(values_a=values_a, values_b=values_b, judge_accepts=("Delaware",))
    document = single_page_document(PAGE_TEXT, client_id="acme-beta", pdf_bytes=PDF_BYTES)
    await seed_page_images(deps.blob, document)
    return await run(document, build_schema(), deps)


def main() -> None:
    """Print each field decision and how it was resolved."""
    audit = asyncio.run(run_contract())
    for decision in audit.field_decisions:
        print(f"{decision.field_name:<16} = {decision.final_value!r:<22} [{decision.path.value}]")
    escalated = [
        g.reason for g in audit.gate_decisions if g.gate == "voting" and g.outcome == "escalated"
    ]
    print(f"escalated to judge: {escalated}")


if __name__ == "__main__":
    main()
