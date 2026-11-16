from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from pdf_extract_core.models.document import (
    Document,
    OcrResult,
    OcrWord,
    Page,
    TriageBand,
    TriageResult,
    document_id,
)
from pdf_extract_core.models.geometry import BoundingBox


def _bbox() -> BoundingBox:
    return BoundingBox(x0=0, y0=0, x1=10, y1=10)


def test_document_id_is_deterministic() -> None:
    data = b"%PDF-1.7 hello"
    assert document_id(data) == document_id(data)


def test_document_id_differs_by_content() -> None:
    assert document_id(b"a") != document_id(b"b")


def test_document_id_format_and_known_value() -> None:
    did = document_id(b"")
    assert did.startswith("sha256:")
    # SHA-256 of the empty byte string.
    assert did == "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"


def test_document_id_large_input_matches_hashlib() -> None:
    import hashlib

    data = b"x" * (3 * (1 << 20) + 7)  # spans several hash chunks
    assert document_id(data) == f"sha256:{hashlib.sha256(data).hexdigest()}"


def test_ocr_result_text_and_mean_confidence() -> None:
    result = OcrResult(
        words=(
            OcrWord(text="hello", bbox=_bbox(), confidence=0.9),
            OcrWord(text="world", bbox=_bbox(), confidence=0.7),
        )
    )
    assert result.text == "hello world"
    assert result.mean_confidence == pytest.approx(0.8)


def test_empty_ocr_result() -> None:
    result = OcrResult()
    assert result.text == ""
    assert result.mean_confidence == 0.0


def test_ocr_word_confidence_bounds() -> None:
    with pytest.raises(ValidationError):
        OcrWord(text="x", bbox=_bbox(), confidence=1.5)
    with pytest.raises(ValidationError):
        OcrWord(text="x", bbox=_bbox(), confidence=-0.1)


def test_triage_result_defaults() -> None:
    triage = TriageResult(band=TriageBand.CLEAN, score=0.1)
    assert triage.signals == {}
    assert triage.reason == ""


def test_page_requires_positive_dimensions() -> None:
    with pytest.raises(ValidationError):
        Page(page_number=1, image_width=0, image_height=100, dpi=200)
    with pytest.raises(ValidationError):
        Page(page_number=0, image_width=100, image_height=100, dpi=200)


def test_page_optional_ocr_and_triage() -> None:
    page = Page(page_number=1, image_width=100, image_height=200, dpi=150)
    assert page.ocr is None
    assert page.triage is None
    assert page.text_layer == ""


def test_document_page_count() -> None:
    page = Page(page_number=1, image_width=100, image_height=200, dpi=150)
    doc = Document(
        document_id=document_id(b"abc"),
        client_id="c1",
        pages=(page, page),
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )
    assert doc.page_count == 2
