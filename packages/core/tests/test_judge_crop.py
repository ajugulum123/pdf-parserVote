"""Page-region cropping for the judge: box selection, real crop, and safe fallbacks."""

import fitz
import pytest

from pdf_extract_core.judge.crop import crop_page_image, select_crop_bbox
from pdf_extract_core.models.decision import GroundingResult, GroundingStatus
from pdf_extract_core.models.geometry import BoundingBox, CoordSpace


def _png(width: int = 300, height: int = 200) -> bytes:
    doc = fitz.open()
    page = doc.new_page(width=width, height=height)
    page.insert_text((20, 100), "INV-42  Total 1250")
    png = bytes(page.get_pixmap(dpi=72).tobytes("png"))
    doc.close()
    return png


def _found(bbox: BoundingBox | None) -> GroundingResult:
    return GroundingResult(status=GroundingStatus.FOUND, bbox=bbox)


def test_select_crop_bbox_unions_found_image_boxes() -> None:
    grounding = [
        _found(BoundingBox(x0=10, y0=20, x1=50, y1=40)),
        _found(BoundingBox(x0=40, y0=10, x1=90, y1=60)),
        GroundingResult(status=GroundingStatus.NOT_FOUND),
    ]
    box = select_crop_bbox(grounding)
    assert box == BoundingBox(x0=10, y0=10, x1=90, y1=60, space=CoordSpace.IMAGE_PX)


def test_select_crop_bbox_none_when_no_usable_box() -> None:
    # A text-layer match (no box) and a pdf_points box both contribute nothing.
    grounding = [
        GroundingResult(status=GroundingStatus.FOUND, bbox=None),
        _found(BoundingBox(x0=0, y0=0, x1=5, y1=5, space=CoordSpace.PDF_POINTS)),
        GroundingResult(status=GroundingStatus.NOT_FOUND),
    ]
    assert select_crop_bbox(grounding) is None


def test_crop_returns_smaller_region() -> None:
    png = _png(300, 200)
    box = BoundingBox(x0=20, y0=80, x1=120, y1=120)
    cropped = crop_page_image(png, box, padding_px=5)
    assert cropped != png
    out = fitz.open(stream=cropped, filetype="png")
    rect = out[0].rect
    out.close()
    # padded box is 110 x 50; crop must be smaller than the full page.
    assert rect.width <= 120 and rect.height <= 60
    assert rect.width < 300 and rect.height < 200


def test_crop_whole_page_when_no_box() -> None:
    png = _png()
    assert crop_page_image(png, None) == png


def test_crop_ignores_pdf_points_box() -> None:
    png = _png()
    box = BoundingBox(x0=10, y0=10, x1=40, y1=40, space=CoordSpace.PDF_POINTS)
    assert crop_page_image(png, box) == png


def test_crop_falls_back_on_undecodable_bytes() -> None:
    box = BoundingBox(x0=10, y0=10, x1=40, y1=40)
    assert crop_page_image(b"not-a-png", box) == b"not-a-png"


def test_crop_empty_bytes_returns_empty() -> None:
    box = BoundingBox(x0=10, y0=10, x1=40, y1=40)
    assert crop_page_image(b"", box) == b""


@pytest.mark.parametrize("padding", [0, 10, 1000])
def test_crop_padding_is_clamped_to_image(padding: int) -> None:
    png = _png(100, 100)
    box = BoundingBox(x0=10, y0=10, x1=90, y1=90)
    cropped = crop_page_image(png, box, padding_px=padding)
    out = fitz.open(stream=cropped, filetype="png")
    rect = out[0].rect
    out.close()
    assert rect.width <= 100 and rect.height <= 100
