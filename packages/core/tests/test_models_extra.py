"""Extra edge cases across the smaller value types."""

from pdf_extract_core.adapters.review import ReviewItem
from pdf_extract_core.models.document import OcrResult, OcrWord
from pdf_extract_core.models.geometry import BoundingBox, CoordSpace
from pdf_extract_core.models.schema import FieldType, Normalization


def test_single_word_mean_confidence() -> None:
    result = OcrResult(
        words=(OcrWord(text="x", bbox=BoundingBox(x0=0, y0=0, x1=1, y1=1), confidence=0.42),)
    )
    assert result.mean_confidence == 0.42
    assert result.text == "x"


def test_bbox_in_pdf_points_space() -> None:
    box = BoundingBox(x0=72, y0=72, x1=144, y1=216, space=CoordSpace.PDF_POINTS)
    assert box.space is CoordSpace.PDF_POINTS
    assert box.width == 72
    assert box.height == 144


def test_field_type_and_normalization_values() -> None:
    assert FieldType.CURRENCY.value == "currency"
    assert set(Normalization) >= {
        Normalization.NONE,
        Normalization.ISO_DATE,
        Normalization.CURRENCY,
        Normalization.TRIM_CASEFOLD,
        Normalization.NUMBER,
    }


def test_review_item_defaults() -> None:
    item = ReviewItem(item_id="r", document_id="d", field_name="f")
    assert item.candidates == ()
    assert item.crop_key is None
    assert item.page_number is None
