"""Layout chunker tests: page vs section, table blocks kept whole, text-layer fallback."""

from datetime import UTC, datetime

from pdf_extract_core.models.document import Document, OcrResult, OcrWord, Page
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_storage_supabase import chunk_document


def _doc(pages: tuple[Page, ...]) -> Document:
    return Document(
        document_id="sha256:doc",
        client_id="client-a",
        pages=pages,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


def _page(number: int, text: str, *, ocr_text: str | None = None) -> Page:
    ocr = None
    if ocr_text is not None:
        box = BoundingBox(x0=0, y0=0, x1=1, y1=1)
        words = tuple(OcrWord(text=w, bbox=box, confidence=0.9) for w in ocr_text.split())
        ocr = OcrResult(words=words)
    return Page(
        page_number=number,
        image_width=100,
        image_height=100,
        dpi=72,
        text_layer=text,
        ocr=ocr,
    )


def test_page_chunking_one_chunk_per_page() -> None:
    doc = _doc((_page(1, "First page body."), _page(2, "Second page body.")))
    chunks = chunk_document(doc, by_section=False)
    assert len(chunks) == 2
    assert chunks[0].chunk_id == "sha256:doc:p1"
    assert chunks[0].page_number == 1
    assert chunks[1].text == "Second page body."


def test_section_chunking_splits_on_blank_lines() -> None:
    text = "Heading one\nintro line\n\nHeading two\nmore text"
    chunks = chunk_document(_doc((_page(1, text),)), by_section=True)
    assert len(chunks) == 2
    assert chunks[0].chunk_id == "sha256:doc:p1:s0"
    assert "Heading one" in chunks[0].text
    assert "Heading two" in chunks[1].text


def test_table_block_kept_whole() -> None:
    # Two table-like blocks separated by a blank line must merge into one chunk.
    text = (
        "Item      Qty   Price\n"
        "Widget    2     10.00\n"
        "\n"
        "Gadget    1     20.00\n"
        "Total           40.00"
    )
    chunks = chunk_document(_doc((_page(1, text),)), by_section=True)
    assert len(chunks) == 1
    assert "Widget" in chunks[0].text
    assert "Gadget" in chunks[0].text
    assert "Total" in chunks[0].text


def test_prose_and_table_separate() -> None:
    text = "Dear customer, please find your invoice below.\n\nItem   Qty   Price\nWidget  2   10.00"
    chunks = chunk_document(_doc((_page(1, text),)), by_section=True)
    assert len(chunks) == 2
    assert "Dear customer" in chunks[0].text
    assert "Widget" in chunks[1].text


def test_empty_pages_skipped() -> None:
    doc = _doc((_page(1, "   "), _page(2, "Real content")))
    chunks = chunk_document(doc, by_section=True)
    assert len(chunks) == 1
    assert chunks[0].page_number == 2


def test_ocr_text_fallback_when_no_text_layer() -> None:
    doc = _doc((_page(1, "", ocr_text="scanned invoice total"),))
    chunks = chunk_document(doc, by_section=False)
    assert len(chunks) == 1
    assert "scanned" in chunks[0].text
