import pytest
from pydantic import ValidationError

from pdf_extract_core.models.geometry import BoundingBox, CoordSpace


def test_defaults_to_image_px() -> None:
    box = BoundingBox(x0=0, y0=0, x1=10, y1=5)
    assert box.space is CoordSpace.IMAGE_PX
    assert box.width == 10
    assert box.height == 5


def test_pdf_points_space() -> None:
    box = BoundingBox(x0=1, y0=2, x1=3, y1=4, space=CoordSpace.PDF_POINTS)
    assert box.space is CoordSpace.PDF_POINTS


def test_is_frozen() -> None:
    box = BoundingBox(x0=0, y0=0, x1=1, y1=1)
    with pytest.raises(ValidationError):
        box.x0 = 5


def test_rejects_reversed_coordinates() -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x0=10, y0=0, x1=1, y1=5)
    with pytest.raises(ValidationError):
        BoundingBox(x0=0, y0=10, x1=5, y1=1)


def test_rejects_negative_coordinates() -> None:
    with pytest.raises(ValidationError):
        BoundingBox(x0=-1, y0=0, x1=5, y1=5)


def test_zero_area_box_allowed() -> None:
    box = BoundingBox(x0=2, y0=2, x1=2, y1=2)
    assert box.width == 0
    assert box.height == 0
