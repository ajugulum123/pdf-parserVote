"""Coordinate spaces and bounding boxes.

A bounding box locates a region on a page. Boxes are immutable and always carry the
coordinate space they are expressed in, so grounding snippets and judge crops can be
mapped reproducibly between the rendered page image and the PDF's own point grid.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, model_validator


class CoordSpace(StrEnum):
    """The coordinate space a :class:`BoundingBox` is expressed in.

    ``image_px`` — pixels on the rendered page image, origin top-left. This is the
    default: OCR word boxes and judge crops share it.
    ``pdf_points`` — PDF points (1/72 inch), origin top-left, as reported by the PDF
    library. Convertible to ``image_px`` via the page's DPI.
    """

    IMAGE_PX = "image_px"
    PDF_POINTS = "pdf_points"


class BoundingBox(BaseModel):
    """An axis-aligned rectangle on a page, origin top-left.

    ``(x0, y0)`` is the top-left corner and ``(x1, y1)`` the bottom-right, so
    ``x0 <= x1`` and ``y0 <= y1``. Coordinates are non-negative and expressed in
    ``space``.
    """

    model_config = ConfigDict(frozen=True)

    x0: float
    y0: float
    x1: float
    y1: float
    space: CoordSpace = CoordSpace.IMAGE_PX

    @model_validator(mode="after")
    def _check_ordering(self) -> "BoundingBox":
        if self.x0 < 0 or self.y0 < 0:
            raise ValueError("bounding box coordinates must be non-negative")
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError("bounding box requires x0 <= x1 and y0 <= y1")
        return self

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0
