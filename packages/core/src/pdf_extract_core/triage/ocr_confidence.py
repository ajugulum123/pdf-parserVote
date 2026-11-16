"""Tier 2: how sure the OCR engine was.

Only computed for pages Tier 1 does not settle, since it requires an OCR pass. Two
measurements over the recognized words:

* ``mean_confidence`` — already on :class:`~pdf_extract_core.models.document.OcrResult`;
  re-exposed here for symmetry.
* ``low_confidence_share`` — the fraction of words below a configurable confidence floor.
  A page the engine mostly guessed at is a messy signal even if its average looks middling.
"""

from pdf_extract_core.models.document import OcrResult


def mean_confidence(ocr: OcrResult) -> float:
    """Mean word confidence, or ``0.0`` when there are no words."""
    return ocr.mean_confidence


def low_confidence_share(ocr: OcrResult, *, threshold: float = 0.6) -> float:
    """Fraction of recognized words with confidence below ``threshold``, in ``[0, 1]``.

    ``0.0`` when there are no words.
    """
    if not ocr.words:
        return 0.0
    low = sum(1 for word in ocr.words if word.confidence < threshold)
    return low / len(ocr.words)
