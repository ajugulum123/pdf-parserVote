"""Tier 2: does the embedded text layer agree with what OCR reads?

When a page's text layer and a fresh OCR of the same page disagree, the text layer is
suspect — this catches plausible-looking but wrong text (e.g. a mis-mapped font that
extracts clean-looking but incorrect characters), which no character-level check sees.

Similarity is the stdlib ``difflib`` ratio over normalized text (case-folded, whitespace
collapsed), so there is no extra dependency. Low similarity is a strong "messy" signal.
"""

from difflib import SequenceMatcher


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()


def text_similarity(text_layer: str, ocr_text: str) -> float:
    """Similarity of the text layer and OCR text in ``[0, 1]`` (1.0 == identical).

    Returns ``1.0`` only when both normalize to the same string; two empty strings count
    as identical. A non-empty text layer against empty OCR (or vice versa) scores ``0.0``.
    """
    left = _normalize(text_layer)
    right = _normalize(ocr_text)
    if not left and not right:
        return 1.0
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()
