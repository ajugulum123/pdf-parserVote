"""The raw triage signals for a page, and the builders that collect them.

:class:`TriageSignals` holds the interpretable measurements each check produces. Fields are
optional because not every signal is available in every context: a page handed to the
pipeline as already-extracted text carries no PDF-structure signals (image ratio, fonts),
and Tier 2 signals exist only after an OCR pass. :meth:`TriageSignals.as_mapping` flattens
the present values to the ``dict[str, float]`` stored in
:class:`~pdf_extract_core.models.document.TriageResult` and logged in the audit record.

Scoring (see :mod:`pdf_extract_core.triage.scoring`) reads these raw values and maps them
to normalized "messy indicators"; keeping raw and normalized separate means the labeled
pages Phase 6 collects can retrain the scorer directly from these audited signals.
"""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from pdf_extract_core.models.document import OcrResult
from pdf_extract_core.triage import (
    agreement,
    density,
    dictionary,
    encoding,
    layout,
    ocr_confidence,
)
from pdf_extract_core.triage.fonts import FontInfo, fonts_missing_tounicode_share
from pdf_extract_core.triage.words import COMMON_WORDS


class TriageSignals(BaseModel):
    """Raw per-page triage measurements; ``None`` means "not measured in this context"."""

    model_config = ConfigDict(frozen=True)

    # Tier 1 — text-layer only (available everywhere)
    char_count: int | None = None
    dict_word_share: float | None = None
    replacement_char_rate: float | None = None
    odd_unicode_rate: float | None = None
    broken_ligature_rate: float | None = None
    # Tier 1 — PDF structure (available only with the source PDF)
    text_density: float | None = None
    image_text_ratio: float | None = None
    fonts_missing_tounicode_share: float | None = None
    # Tier 2 — requires an OCR pass
    ocr_mean_confidence: float | None = None
    ocr_low_confidence_share: float | None = None
    text_ocr_similarity: float | None = None

    def as_mapping(self) -> dict[str, float]:
        """The present signals as a flat ``dict[str, float]`` for the audit record."""
        return {name: float(value) for name, value in self.__dict__.items() if value is not None}

    def merge(self, **updates: float | int | None) -> "TriageSignals":
        """Return a copy with ``updates`` applied (ignoring ``None`` values)."""
        clean = {key: value for key, value in updates.items() if value is not None}
        return self.model_copy(update=clean)


def text_layer_signals(text: str, *, vocabulary: frozenset[str] = COMMON_WORDS) -> TriageSignals:
    """Tier 1 signals computable from the text layer alone (no PDF structure, no OCR)."""
    return TriageSignals(
        char_count=density.char_count(text),
        dict_word_share=dictionary.dict_word_share(text, vocabulary=vocabulary),
        replacement_char_rate=encoding.replacement_char_rate(text),
        odd_unicode_rate=encoding.odd_unicode_rate(text),
        broken_ligature_rate=encoding.broken_ligature_rate(text),
    )


def add_structure_signals(
    signals: TriageSignals,
    *,
    text_area: float,
    page_area: float,
    image_area: float,
    fonts: Sequence[FontInfo],
) -> TriageSignals:
    """Add the PDF-structure Tier 1 signals (density, image ratio, font decodability)."""
    return signals.merge(
        text_density=density.text_density(text_area, page_area),
        image_text_ratio=layout.image_text_ratio(image_area, text_area),
        fonts_missing_tounicode_share=fonts_missing_tounicode_share(fonts),
    )


def add_tier2_signals(
    signals: TriageSignals,
    *,
    text_layer: str,
    ocr: OcrResult,
    low_confidence_threshold: float = 0.6,
) -> TriageSignals:
    """Add Tier 2 signals from an OCR pass (confidence and text/OCR agreement)."""
    return signals.merge(
        ocr_mean_confidence=ocr_confidence.mean_confidence(ocr),
        ocr_low_confidence_share=ocr_confidence.low_confidence_share(
            ocr, threshold=low_confidence_threshold
        ),
        text_ocr_similarity=agreement.text_similarity(text_layer, ocr.text),
    )
