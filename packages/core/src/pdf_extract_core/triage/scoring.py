"""Combine signals into one score and a band.

The scorer maps each raw signal to a normalized *messy indicator* in ``[0, 1]`` (higher =
messier), then takes a configurable weighted sum through a logistic function to a score in
``[0, 1]``. This is exactly a logistic-regression form ``sigmoid(bias + Σ wᵢ·xᵢ)``, so the
hand-set defaults here can later be replaced wholesale by weights and a bias trained on the
labeled pages from Phase 6 — no code change, just a different :class:`TriageConfig`.

Signals that were not measured contribute nothing (indicator 0): a confidently clean
digital page scores low on the text-only signals alone, which is what lets Tier 1 settle it
without an OCR pass.

Bands are deliberately **biased toward messy**: a false ``clean`` creates silent bad data,
while a false ``messy`` only costs an OCR pass. The clean band is narrow, the uncertain
band sits above it, and anything at or above ``messy_threshold`` is messy.
"""

import math

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.document import TriageBand, TriageResult
from pdf_extract_core.triage.signals import TriageSignals
from pdf_extract_core.triage.words import COMMON_WORDS

# Indicator names (the features of the logistic model); also the weight keys.
LOW_TEXT = "low_text"
LOW_DENSITY = "low_density"
NON_DICTIONARY = "non_dictionary"
REPLACEMENT_CHARS = "replacement_chars"
ODD_UNICODE = "odd_unicode"
BROKEN_LIGATURES = "broken_ligatures"
IMAGE_HEAVY = "image_heavy"
FONTS_NO_TOUNICODE = "fonts_no_tounicode"
OCR_LOW_CONFIDENCE = "ocr_low_confidence"
TEXT_OCR_DISAGREEMENT = "text_ocr_disagreement"

_DEFAULT_WEIGHTS: dict[str, float] = {
    LOW_TEXT: 2.5,
    LOW_DENSITY: 1.0,
    NON_DICTIONARY: 2.0,
    REPLACEMENT_CHARS: 3.0,
    ODD_UNICODE: 2.0,
    BROKEN_LIGATURES: 2.5,
    IMAGE_HEAVY: 1.5,
    FONTS_NO_TOUNICODE: 2.0,
    OCR_LOW_CONFIDENCE: 2.0,
    TEXT_OCR_DISAGREEMENT: 3.0,
}


class TriageConfig(BaseModel):
    """Configurable weights, normalization params and band thresholds for triage."""

    model_config = ConfigDict(frozen=True)

    weights: dict[str, float] = Field(default_factory=lambda: dict(_DEFAULT_WEIGHTS))
    bias: float = -2.2  # sigmoid(bias) ≈ 0.10 is a clean page's floor score

    # Band thresholds (on the 0..1 score). Narrow clean band, messy-biased.
    clean_threshold: float = 0.35
    messy_threshold: float = 0.60
    # Run Tier 2 when Tier 1 is uncertain or lands within this margin of a threshold.
    tier2_margin: float = 0.10

    # Signal normalization parameters.
    min_chars: int = 80  # below this, the page reads as near-empty (scanned)
    min_density: float = 0.02  # text area below this fraction of the page is sparse
    replacement_scale: float = 50.0  # even a small replacement-char rate is damning
    odd_unicode_scale: float = 50.0
    broken_ligature_scale: float = 20.0
    image_ratio_midpoint: float = 3.0  # image:text ratio giving a 0.5 indicator

    domain_vocabulary: frozenset[str] = frozenset()

    def vocabulary(self) -> frozenset[str]:
        """The effective vocabulary: bundled common words plus any domain terms."""
        return COMMON_WORDS | self.domain_vocabulary


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def indicators(signals: TriageSignals, config: TriageConfig) -> dict[str, float]:
    """Map raw signals to normalized ``[0, 1]`` messy indicators (missing ones omitted)."""
    out: dict[str, float] = {}
    if signals.char_count is not None:
        out[LOW_TEXT] = _clamp(1.0 - signals.char_count / config.min_chars)
    if signals.text_density is not None:
        out[LOW_DENSITY] = _clamp(1.0 - signals.text_density / config.min_density)
    if signals.dict_word_share is not None:
        out[NON_DICTIONARY] = _clamp(1.0 - signals.dict_word_share)
    if signals.replacement_char_rate is not None:
        out[REPLACEMENT_CHARS] = _clamp(signals.replacement_char_rate * config.replacement_scale)
    if signals.odd_unicode_rate is not None:
        out[ODD_UNICODE] = _clamp(signals.odd_unicode_rate * config.odd_unicode_scale)
    if signals.broken_ligature_rate is not None:
        out[BROKEN_LIGATURES] = _clamp(signals.broken_ligature_rate * config.broken_ligature_scale)
    if signals.image_text_ratio is not None:
        ratio = signals.image_text_ratio
        out[IMAGE_HEAVY] = ratio / (ratio + config.image_ratio_midpoint)
    if signals.fonts_missing_tounicode_share is not None:
        out[FONTS_NO_TOUNICODE] = _clamp(signals.fonts_missing_tounicode_share)
    if signals.ocr_low_confidence_share is not None:
        out[OCR_LOW_CONFIDENCE] = _clamp(signals.ocr_low_confidence_share)
    if signals.text_ocr_similarity is not None:
        out[TEXT_OCR_DISAGREEMENT] = _clamp(1.0 - signals.text_ocr_similarity)
    return out


def score_value(signals: TriageSignals, config: TriageConfig) -> float:
    """The logistic score in ``[0, 1]`` (higher = messier)."""
    linear = config.bias
    for name, indicator in indicators(signals, config).items():
        linear += config.weights.get(name, 0.0) * indicator
    return 1.0 / (1.0 + math.exp(-linear))


def band_for(score: float, config: TriageConfig) -> TriageBand:
    """The band for a score: clean < clean_threshold ≤ uncertain < messy_threshold ≤ messy."""
    if score >= config.messy_threshold:
        return TriageBand.MESSY
    if score < config.clean_threshold:
        return TriageBand.CLEAN
    return TriageBand.UNCERTAIN


def needs_tier2(score: float, config: TriageConfig) -> bool:
    """Whether Tier 1 left the page unsettled enough to warrant an OCR pass.

    True when the band is uncertain, or when a clean/messy score sits within
    ``tier2_margin`` of its threshold — the ambiguous edge where a second opinion is cheap
    insurance against a false clean.
    """
    band = band_for(score, config)
    if band is TriageBand.UNCERTAIN:
        return True
    return abs(score - config.clean_threshold) <= config.tier2_margin or (
        abs(score - config.messy_threshold) <= config.tier2_margin
    )


def _reason(band: TriageBand, inds: dict[str, float]) -> str:
    top = sorted(inds.items(), key=lambda kv: kv[1], reverse=True)[:3]
    drivers = ", ".join(f"{name}={value:.2f}" for name, value in top if value > 0.0)
    return f"band={band.value}; top signals: {drivers}" if drivers else f"band={band.value}"


def score(signals: TriageSignals, config: TriageConfig | None = None) -> TriageResult:
    """Score ``signals`` into a :class:`TriageResult` (band, score, signals, reason)."""
    config = config or TriageConfig()
    value = score_value(signals, config)
    band = band_for(value, config)
    return TriageResult(
        band=band,
        score=value,
        signals=signals.as_mapping(),
        reason=_reason(band, indicators(signals, config)),
    )
