"""Builders for service-api tests: documents, schemas and run-request payloads.

Kept deliberately small; they produce the JSON the HTTP layer accepts and the core objects
the ``RunManager`` accepts, so the start → suspend → resume → complete cycle can be driven
without API keys or network.
"""

from datetime import UTC, datetime
from typing import Any

from pdf_extract_core import (
    Document,
    FieldSchema,
    FieldSpec,
    FieldType,
    Normalization,
    Page,
    TriageBand,
    TriageResult,
)
from pdf_extract_core.testing import samples

# A page whose text layer grounds the "total" and "notes" values but not the invoice
# number, so the two voters' disagreement on the (critical) invoice number escalates.
ESCALATING_TEXT = "ACME Corp Invoice Total: $1,250.00 notes: paid in full"


def clean_page(text_layer: str) -> Page:
    """A single clean page with no image (no OCR, no blob needed)."""
    return Page(
        page_number=1,
        image_width=1700,
        image_height=2200,
        dpi=200,
        text_layer=text_layer,
        triage=TriageResult(band=TriageBand.CLEAN, score=0.05, reason="clean"),
    )


def document(text_layer: str) -> Document:
    return Document(
        document_id=samples.sample_document_id(),
        client_id="client-acme",
        pages=(clean_page(text_layer),),
        created_at=datetime(2026, 1, 15, tzinfo=UTC),
    )


def single_field_schema(name: str = "invoice_id") -> FieldSchema:
    return FieldSchema(
        doc_type="invoice",
        fields=(
            FieldSpec(
                name=name,
                type=FieldType.STRING,
                normalization=Normalization.TRIM_CASEFOLD,
                critical=True,
            ),
        ),
    )


def _json(obj: Any) -> Any:
    return obj.model_dump(mode="json", by_alias=True)


def escalating_run_payload() -> dict[str, Any]:
    """A run that accepts total + notes and escalates the invoice number to review."""
    return {
        "document": _json(document(ESCALATING_TEXT)),
        "schema": _json(samples.make_schema()),
        "providers": {
            "llm_a": {
                "values": {
                    "invoice_number": "INV-42",
                    "total": "$1,250.00",
                    "notes": "paid in full",
                }
            },
            "llm_b": {
                "values": {
                    "invoice_number": "INV-99",
                    "total": "$1,250.00",
                    "notes": "paid in full",
                }
            },
            "judge": {"accepts": []},
        },
    }


def agreeing_run_payload() -> dict[str, Any]:
    """A run where every field agrees and grounds, so it completes without review."""
    text = "ACME Corp Invoice INV-42 Total: $1,250.00 notes: paid in full"
    agree = {"invoice_number": "INV-42", "total": "$1,250.00", "notes": "paid in full"}
    return {
        "document": _json(document(text)),
        "schema": _json(samples.make_schema()),
        "providers": {
            "llm_a": {"values": agree},
            "llm_b": {"values": agree},
            "judge": {"accepts": []},
        },
    }
