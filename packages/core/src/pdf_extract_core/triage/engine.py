"""Orchestration: run Tier 1, and escalate to Tier 2 only when Tier 1 is unsettled.

Three entry points, in order of how much context the caller has:

* :func:`triage_text` — text layer only (no PDF structure, no OCR). Synchronous and fast;
  the pipeline uses it for pages that arrive already extracted.
* :func:`triage_features` — Tier 1 over :class:`PdfPageFeatures` (adds density, image ratio
  and fonts). Synchronous.
* :func:`triage_page` — the full decision: Tier 1, then, when
  :func:`~pdf_extract_core.triage.scoring.needs_tier2` says the result is ambiguous and an
  :class:`OcrEngine` is available, an OCR pass that adds the Tier 2 signals and re-scores.
  Asynchronous, because OCR is I/O/CPU-bound and goes through the adapter interface — never
  a vendor SDK.

Every path returns a :class:`TriageResult` whose ``signals`` and ``reason`` are recorded in
the audit record. LLM self-reported confidence is never consulted.
"""

from pdf_extract_core.adapters.ocr import OcrEngine
from pdf_extract_core.models.document import TriageResult
from pdf_extract_core.triage import scoring, signals
from pdf_extract_core.triage.pdfdoc import PdfPageFeatures
from pdf_extract_core.triage.scoring import TriageConfig


def triage_text(text: str, config: TriageConfig | None = None) -> TriageResult:
    """Triage a page from its text layer alone (Tier 1, text signals only)."""
    config = config or TriageConfig()
    sig = signals.text_layer_signals(text, vocabulary=config.vocabulary())
    return scoring.score(sig, config)


def _tier1_signals(features: PdfPageFeatures, config: TriageConfig) -> signals.TriageSignals:
    sig = signals.text_layer_signals(features.text, vocabulary=config.vocabulary())
    return signals.add_structure_signals(
        sig,
        text_area=features.text_area,
        page_area=features.page_area,
        image_area=features.image_area,
        fonts=features.fonts,
    )


def triage_features(features: PdfPageFeatures, config: TriageConfig | None = None) -> TriageResult:
    """Triage a page from its structural features (full Tier 1, no OCR)."""
    config = config or TriageConfig()
    return scoring.score(_tier1_signals(features, config), config)


async def triage_page(
    features: PdfPageFeatures,
    *,
    ocr: OcrEngine | None = None,
    config: TriageConfig | None = None,
) -> TriageResult:
    """Triage a page end to end, escalating to an OCR-backed Tier 2 only when unsettled.

    Tier 2 runs only when Tier 1 is ambiguous (:func:`needs_tier2`) *and* both an OCR engine
    and a rendered page image (``features.image_png``) are available; otherwise the Tier 1
    result stands. A confidently clean page never triggers OCR — the millisecond path.
    """
    config = config or TriageConfig()
    tier1 = _tier1_signals(features, config)
    value = scoring.score_value(tier1, config)
    if not (scoring.needs_tier2(value, config) and ocr is not None and features.image_png):
        return scoring.score(tier1, config)
    ocr_result = await ocr.ocr(features.image_png)
    tier2 = signals.add_tier2_signals(tier1, text_layer=features.text, ocr=ocr_result)
    return scoring.score(tier2, config)
