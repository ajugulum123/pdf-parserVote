"""Page triage: deterministic, mostly model-free page-quality labeling.

Labels each page ``clean`` / ``messy`` / ``uncertain`` so OCR runs only when needed. Tier 1
is structural and runs on every page with no model calls; Tier 2 adds an OCR pass and a
text/OCR agreement check only for pages Tier 1 does not settle. Signals combine into one
configurable, logistic-weighted score with messy-biased band thresholds.

Public surface: the orchestration entry points, the scoring config and result, the signal
container, and the PyMuPDF feature extractor.
"""

from pdf_extract_core.triage.engine import triage_features, triage_page, triage_text
from pdf_extract_core.triage.fonts import FontInfo
from pdf_extract_core.triage.pdfdoc import (
    PdfPageFeatures,
    extract_features,
    pymupdf_version,
    render_page_png,
)
from pdf_extract_core.triage.scoring import TriageConfig, band_for, needs_tier2, score
from pdf_extract_core.triage.signals import TriageSignals

__all__ = [
    "FontInfo",
    "PdfPageFeatures",
    "TriageConfig",
    "TriageSignals",
    "band_for",
    "extract_features",
    "needs_tier2",
    "pymupdf_version",
    "render_page_png",
    "score",
    "triage_features",
    "triage_page",
    "triage_text",
]
