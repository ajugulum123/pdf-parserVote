"""Tier 1: the balance of image to text on the page.

A scanned page is almost all image and almost no text; a clean digital page is the
reverse. ``image_text_ratio`` is image area divided by text area (both reported by the PDF
library), so a large value means the page is dominated by imagery and its text — if any —
is probably not the real content.
"""

# Area (in square points) attributed to text when the page has none, so a page that is
# all image but has zero measured text area still yields a large, finite ratio instead of
# dividing by zero.
_MIN_TEXT_AREA = 1.0


def image_text_ratio(image_area: float, text_area: float) -> float:
    """Image area divided by text area, with a floor on the denominator.

    ``0.0`` when there is no image area. Larger means more image-dominated (messier).
    """
    image = max(0.0, image_area)
    text = max(_MIN_TEXT_AREA, text_area)
    return image / text
