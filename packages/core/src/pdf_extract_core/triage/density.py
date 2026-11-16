"""Tier 1: how much text is on the page, and how densely it is laid out.

Two cheap, deterministic measurements, no model calls:

* ``char_count`` — characters in the page's text layer. A near-empty text layer is the
  strongest early sign of a scanned page whose text must come from OCR.
* ``text_density`` — the fraction of the page's area covered by text blocks (text area /
  page area, both from the PDF library). A page that is mostly image with a sliver of text
  is a messy signal even when a few characters are present.
"""


def char_count(text: str) -> int:
    """Number of non-whitespace characters in ``text``."""
    return sum(1 for ch in text if not ch.isspace())


def text_density(text_area: float, page_area: float) -> float:
    """Fraction of the page covered by text, clamped to ``[0, 1]``.

    ``0.0`` when the page has no area (degenerate) or no text blocks.
    """
    if page_area <= 0.0:
        return 0.0
    return max(0.0, min(1.0, text_area / page_area))
