"""Tests for the parser framework, value validation and the example invoice parser."""

from datetime import UTC, datetime

from pdf_extract_core.models.document import Document, OcrResult, OcrWord, Page
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.models.schema import FieldSchema, FieldSpec, FieldType
from pdf_extract_core.parsers import InvoiceParser, ParserRegistry, validate_value


def _schema() -> FieldSchema:
    return FieldSchema(
        doc_type="invoice",
        fields=(
            FieldSpec(name="invoice_number", type=FieldType.STRING, critical=True),
            FieldSpec(name="total", type=FieldType.CURRENCY, critical=True),
            FieldSpec(name="date", type=FieldType.DATE, critical=True),
            FieldSpec(name="notes", type=FieldType.STRING, critical=False),
        ),
    )


def _doc(text: str, *, ocr: OcrResult | None = None) -> Document:
    page = Page(
        page_number=1,
        image_key="k",
        image_width=1000,
        image_height=1400,
        dpi=200,
        text_layer=text,
        ocr=ocr,
    )
    return Document(
        document_id="sha256:abc",
        client_id="c",
        pages=(page,),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_invoice_parser_extracts_known_fields() -> None:
    doc = _doc("Invoice INV-42\nTotal Due: $1,250.00\nDate: 2026-01-15\nNotes: see attached")
    parsed = InvoiceParser().parse(doc, _schema())
    assert parsed["invoice_number"] == "INV-42"
    assert parsed["total"] == "$1,250.00"
    assert parsed["date"] == "2026-01-15"
    # Free-text notes are not a pattern the parser extracts → it abstains.
    assert "notes" not in parsed


def test_invoice_parser_abstains_when_nothing_matches() -> None:
    doc = _doc("A letter with no invoice fields at all.")
    parsed = InvoiceParser().parse(doc, _schema())
    assert parsed == {}


def test_invoice_parser_falls_back_to_ocr_text() -> None:
    # Text layer empty → the parser reads the OCR text instead.
    ocr = OcrResult(
        words=(
            OcrWord(text="Invoice", bbox=BoundingBox(x0=0, y0=0, x1=10, y1=10), confidence=0.9),
            OcrWord(text="INV-7", bbox=BoundingBox(x0=20, y0=0, x1=40, y1=10), confidence=0.9),
        )
    )
    doc = _doc("", ocr=ocr)
    parsed = InvoiceParser().parse(doc, _schema())
    assert parsed["invoice_number"] == "INV-7"


def test_invoice_parser_picks_largest_amount_without_label() -> None:
    doc = _doc("Invoice INV-9\nSubtotal $100.00\nShipping $9.99\nTax $5.00\n$114.99")
    parsed = InvoiceParser().parse(doc, _schema())
    assert parsed["total"] == "$114.99"


def test_registry_dispatches_by_doc_type() -> None:
    registry = ParserRegistry()
    registry.register(InvoiceParser())
    doc = _doc("Invoice INV-42 Total: $10.00")
    assert registry.parse(doc, _schema())["invoice_number"] == "INV-42"
    other = FieldSchema(doc_type="receipt", fields=(FieldSpec(name="x", type=FieldType.STRING),))
    assert registry.parse(doc, other) == {}  # no parser registered for receipts


def test_validate_value_by_type() -> None:
    assert validate_value("42", FieldSpec(name="n", type=FieldType.INTEGER)) is True
    assert validate_value("4.2", FieldSpec(name="n", type=FieldType.INTEGER)) is False
    assert validate_value("$1,250.00", FieldSpec(name="c", type=FieldType.CURRENCY)) is True
    assert validate_value("abc", FieldSpec(name="c", type=FieldType.NUMBER)) is False
    assert validate_value("2026-01-15", FieldSpec(name="d", type=FieldType.DATE)) is True
    assert validate_value("not a date", FieldSpec(name="d", type=FieldType.DATE)) is False
    assert validate_value("  ", FieldSpec(name="s", type=FieldType.STRING)) is False
    assert validate_value("yes", FieldSpec(name="b", type=FieldType.BOOLEAN)) is True
