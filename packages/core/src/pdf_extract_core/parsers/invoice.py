"""An example deterministic parser for invoices.

This is the worked example that makes the sample run real: regex/layout rules over the
page text (text layer, falling back to OCR text) for the common invoice fields. It is
intentionally small and conservative — it extracts a field only when a clear pattern
matches and the value validates, and otherwise abstains so an LLM voter decides. It keys
off the schema's field names (``invoice_number``, ``total``/``amount``, ``date``), so it
serves the ``invoice`` schema without hardcoding any one client's layout.
"""

import re

from pdf_extract_core.models.document import Document
from pdf_extract_core.models.schema import FieldSchema
from pdf_extract_core.parsers.base import validate_value

_INVOICE_NUMBER = re.compile(
    r"(?:invoice|inv)\s*(?:no\.?|number|#)?\s*[:#]?\s*([A-Za-z]*[-\s]?\d[\w\-]*)",
    re.IGNORECASE,
)
_AMOUNT = re.compile(r"[$€£]\s?\d[\d,]*(?:\.\d{1,2})?|\d[\d,]*\.\d{2}")
_TOTAL_LINE = re.compile(
    r"\b(?:grand\s+total|total\s+due|balance\s+due|total)\b\s*[:\-]?\s*(" + _AMOUNT.pattern + r")",
    re.IGNORECASE,
)
_DATE = re.compile(
    r"\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}"
    r"|(?:\d{1,2}\s+)?[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4}"
    r"|\d{1,2}\s+[A-Za-z]{3,9}\.?\s+\d{4}"
)

# Field names this parser knows how to extract, mapped to their extractor.
_INVOICE_NUMBER_FIELDS = frozenset({"invoice_number", "invoice_no", "invoice_id"})
_TOTAL_FIELDS = frozenset({"total", "amount", "amount_due", "grand_total", "total_due"})
_DATE_FIELDS = frozenset({"date", "invoice_date", "issue_date"})


class InvoiceParser:
    """Deterministic invoice field extraction."""

    doc_type = "invoice"

    def parse(self, document: Document, schema: FieldSchema) -> dict[str, str]:
        text = _page_text(document)
        if not text:
            return {}
        extracted: dict[str, str] = {}
        for spec in schema.fields:
            value = self._extract(spec.name, text)
            if value is not None and validate_value(value, spec):
                extracted[spec.name] = value
        return extracted

    def _extract(self, field_name: str, text: str) -> str | None:
        if field_name in _INVOICE_NUMBER_FIELDS:
            match = _INVOICE_NUMBER.search(text)
            return match.group(1).strip() if match else None
        if field_name in _TOTAL_FIELDS:
            return self._extract_total(text)
        if field_name in _DATE_FIELDS:
            match = _DATE.search(text)
            return match.group(0).strip() if match else None
        return None

    def _extract_total(self, text: str) -> str | None:
        labelled = _TOTAL_LINE.search(text)
        if labelled:
            return labelled.group(1).strip()
        # No labelled total: fall back to the largest currency amount on the page.
        amounts: list[str] = _AMOUNT.findall(text)
        if not amounts:
            return None
        return max(amounts, key=_amount_value).strip()


def _page_text(document: Document) -> str:
    """Text layer of all pages, falling back to OCR text where a layer is empty."""
    parts: list[str] = []
    for page in document.pages:
        if page.text_layer.strip():
            parts.append(page.text_layer)
        elif page.ocr is not None:
            parts.append(page.ocr.text)
    return "\n".join(parts)


def _amount_value(amount: str) -> float:
    digits = re.sub(r"[^\d.]", "", amount.replace(",", ""))
    try:
        return float(digits) if digits else 0.0
    except ValueError:
        return 0.0
