"""Choose a triage clean/messy threshold from the labeled page set.

Each labeled page is scored by the real deterministic triage (0 = clean … 1 = messy): a
fixture-PDF page through the full Tier-1 structural signals, an inline page through the
text-only signals. Sweeping a candidate threshold, a page scoring below it is called
``clean`` and at/above it ``messy``. Two error rates matter, and they trade off:

* **false-clean** — a labeled-messy page called clean. This is the dangerous one: it lets a
  bad text layer through as a final value with no OCR.
* **false-messy** — a labeled-clean page called messy. Harmless but costs an OCR pass.

The recommendation is deliberately **messy-biased** (per the build plan): the threshold with
the fewest false-cleans, breaking ties toward fewer false-messies.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from pdf_extract_core.triage import engine
from pdf_extract_core.triage.pdfdoc import extract_features
from pdf_extract_evals.dataset import LabeledPage, LabeledPageSet, PageLabel
from pdf_extract_evals.metrics import Rate

# Default sweep: 0.05 … 0.95 in 0.05 steps. Fine enough to see the trade-off without noise.
DEFAULT_THRESHOLDS: tuple[float, ...] = tuple(round(0.05 * i, 2) for i in range(1, 20))


class PageScore(BaseModel):
    """A labeled page and the triage score it received."""

    model_config = ConfigDict(frozen=True)

    page_id: str
    label: PageLabel
    score: float


class ThresholdResult(BaseModel):
    """The two error rates at one candidate threshold."""

    model_config = ConfigDict(frozen=True)

    threshold: float
    false_clean: Rate  # labeled messy, called clean — over the labeled-messy pages
    false_messy: Rate  # labeled clean, called messy — over the labeled-clean pages


class CalibrationReport(BaseModel):
    """Per-page scores, per-threshold error rates, and the recommended threshold."""

    model_config = ConfigDict(frozen=True)

    page_scores: tuple[PageScore, ...]
    results: tuple[ThresholdResult, ...]
    recommended_threshold: float
    clean_count: int
    messy_count: int


def page_score(page: LabeledPage, *, fixtures_root: str | Path | None = None) -> float:
    """The triage score in ``[0, 1]`` (higher = messier) for a labeled page."""
    if page.text_layer is not None:
        return engine.triage_text(page.text_layer).score
    if fixtures_root is None:
        raise ValueError(f"page {page.page_id!r} needs a PDF fixture; no fixtures_root given")
    assert page.pdf_fixture is not None  # validated: exactly one source
    pdf_bytes = (Path(fixtures_root) / page.pdf_fixture).read_bytes()
    features = extract_features(pdf_bytes)
    return engine.triage_features(features[page.page_index]).score


def _threshold_result(threshold: float, scores: list[PageScore]) -> ThresholdResult:
    messy = [s for s in scores if s.label is PageLabel.MESSY]
    clean = [s for s in scores if s.label is PageLabel.CLEAN]
    false_clean = sum(1 for s in messy if s.score < threshold)
    false_messy = sum(1 for s in clean if s.score >= threshold)
    return ThresholdResult(
        threshold=threshold,
        false_clean=Rate(count=false_clean, total=len(messy)),
        false_messy=Rate(count=false_messy, total=len(clean)),
    )


def _recommend(results: list[ThresholdResult]) -> float:
    # Messy-biased: fewest false-cleans first, then fewest false-messies.
    best = min(results, key=lambda r: (r.false_clean.count, r.false_messy.count))
    return best.threshold


def calibrate(
    page_set: LabeledPageSet,
    *,
    fixtures_root: str | Path | None = None,
    thresholds: tuple[float, ...] = DEFAULT_THRESHOLDS,
) -> CalibrationReport:
    """Score every labeled page and sweep ``thresholds`` into a calibration report."""
    scores = [
        PageScore(
            page_id=p.page_id, label=p.label, score=page_score(p, fixtures_root=fixtures_root)
        )
        for p in page_set.pages
    ]
    results = [_threshold_result(t, scores) for t in thresholds]
    return CalibrationReport(
        page_scores=tuple(scores),
        results=tuple(results),
        recommended_threshold=_recommend(results),
        clean_count=sum(1 for s in scores if s.label is PageLabel.CLEAN),
        messy_count=sum(1 for s in scores if s.label is PageLabel.MESSY),
    )
