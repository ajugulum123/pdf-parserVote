"""Crop the page region the judge needs to see.

The judge is shown only the part of the page where the candidate values were grounded, not
the whole document. :func:`select_crop_bbox` unions the grounded bounding boxes of the
candidates (image-pixel boxes only); :func:`crop_page_image` renders that region out of the
page PNG. Cropping is best-effort: with no usable box, or on any decode failure, the whole
page image is returned so a field is never dropped for want of a crop.

PyMuPDF (``fitz``) is the pinned PDF/image library the core already depends on; this is the
only Phase-4 module that touches it. A page PNG opened as a document sits at 72 DPI, so one
image pixel maps to one point and an ``image_px`` box clips the render one-to-one.
"""

from collections.abc import Iterable

import fitz

from pdf_extract_core.models.decision import GroundingResult
from pdf_extract_core.models.geometry import BoundingBox, CoordSpace


def select_crop_bbox(grounding: Iterable[GroundingResult]) -> BoundingBox | None:
    """Union the grounded ``image_px`` boxes into one region, or ``None`` if there are none.

    Only boxes in :attr:`CoordSpace.IMAGE_PX` are used, because the crop operates on the
    rendered page image; a text-layer match (no box) or a ``pdf_points`` box contributes
    nothing and the caller falls back to the whole page.
    """
    boxes = [
        result.bbox
        for result in grounding
        if result.found and result.bbox is not None and result.bbox.space is CoordSpace.IMAGE_PX
    ]
    if not boxes:
        return None
    return BoundingBox(
        x0=min(b.x0 for b in boxes),
        y0=min(b.y0 for b in boxes),
        x1=max(b.x1 for b in boxes),
        y1=max(b.y1 for b in boxes),
        space=CoordSpace.IMAGE_PX,
    )


def crop_page_image(image_bytes: bytes, bbox: BoundingBox | None, *, padding_px: int = 24) -> bytes:
    """Return the ``bbox`` region of ``image_bytes`` as PNG, padded by ``padding_px``.

    Falls back to the whole image when ``bbox`` is ``None``, is not an ``image_px`` box, or
    when the image cannot be decoded or clipped.
    """
    if bbox is None or bbox.space is not CoordSpace.IMAGE_PX or not image_bytes:
        return image_bytes
    try:
        with fitz.open(stream=image_bytes, filetype="png") as image:
            page = image[0]
            rect = page.rect
            clip = fitz.Rect(
                max(0.0, bbox.x0 - padding_px),
                max(0.0, bbox.y0 - padding_px),
                min(rect.x1, bbox.x1 + padding_px),
                min(rect.y1, bbox.y1 + padding_px),
            )
            if clip.is_empty or clip.is_infinite:
                return image_bytes
            return bytes(page.get_pixmap(clip=clip).tobytes("png"))
    except Exception:
        # Any decode/clip failure must not drop the field: show the whole page instead.
        return image_bytes
