"""Deterministic grounding: does a value literally appear on the page?

A value accepted by the gate must be shown to exist in the page's own text — the text
layer or the OCR words — so a hallucinated value is never stored as final. Grounding
tries, in order: an exact match of the raw surface form, an exact match of the normalized
value against normalized page tokens (so ``"$1,250.00"`` on the page grounds the
normalized ``"1250"``), then a tight fuzzy match for OCR noise. When the match lands on
OCR words it carries their union bounding box; a text-layer-only match carries the page
and snippet but no box (the text layer has no coordinates).
"""

from collections.abc import Callable
from difflib import SequenceMatcher

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_core.models.decision import GroundingResult, GroundingStatus
from pdf_extract_core.models.document import OcrWord, Page
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.models.schema import FieldSpec
from pdf_extract_core.normalize import NormalizationConfig, normalize

# A predicate over the joined, case-folded text of a candidate word run.
_Predicate = Callable[[str], bool]


class GroundingConfig(BaseModel):
    """Tunable inputs to grounding."""

    model_config = ConfigDict(frozen=True)

    enable_fuzzy: bool = True
    fuzzy_threshold: float = Field(default=0.85, ge=0.0, le=1.0)


def ground(
    raw_value: str,
    normalized_value: str,
    page: Page,
    spec: FieldSpec,
    config: GroundingConfig | None = None,
    norm_config: NormalizationConfig | None = None,
) -> GroundingResult:
    """Locate ``raw_value`` / ``normalized_value`` on ``page``; return where it was found."""
    cfg = config if config is not None else GroundingConfig()
    words = list(page.ocr.words) if page.ocr is not None else []

    exact = _exact(raw_value, page, words)
    if exact is not None:
        return exact

    by_token = _normalized_token(normalized_value, page, words, spec, norm_config)
    if by_token is not None:
        return by_token

    if cfg.enable_fuzzy:
        fuzzy = _fuzzy(normalized_value, page, words, spec, cfg, norm_config)
        if fuzzy is not None:
            return fuzzy

    return GroundingResult(status=GroundingStatus.NOT_FOUND)


def _found(page: Page, snippet: str, score: float, bbox: BoundingBox | None) -> GroundingResult:
    return GroundingResult(
        status=GroundingStatus.FOUND,
        page_number=page.page_number,
        bbox=bbox,
        snippet=snippet,
        match_score=score,
    )


def _exact(raw_value: str, page: Page, words: list[OcrWord]) -> GroundingResult | None:
    """Exact (case-insensitive) substring match of the raw surface form."""
    needle = raw_value.strip().casefold()
    if not needle:
        return None
    # OCR words first so an exact hit carries a bounding box.
    span = _match_words(words, lambda joined: needle in joined)
    if span is not None:
        bbox, snippet = span
        return _found(page, snippet, 1.0, bbox)
    if needle in page.text_layer.casefold():
        return _found(page, raw_value.strip(), 1.0, None)
    return None


def _normalized_token(
    normalized_value: str,
    page: Page,
    words: list[OcrWord],
    spec: FieldSpec,
    norm_config: NormalizationConfig | None,
) -> GroundingResult | None:
    """Match the normalized value against individually normalized page tokens."""
    if not normalized_value:
        return None
    for word in words:
        if _norm_token(word.text, spec, norm_config) == normalized_value:
            return _found(page, word.text, 1.0, word.bbox)
    for token in page.text_layer.split():
        if _norm_token(token, spec, norm_config) == normalized_value:
            return _found(page, token, 1.0, None)
    return None


def _fuzzy(
    normalized_value: str,
    page: Page,
    words: list[OcrWord],
    spec: FieldSpec,
    config: GroundingConfig,
    norm_config: NormalizationConfig | None,
) -> GroundingResult | None:
    """Tight fuzzy match of the normalized value against normalized page tokens."""
    if not normalized_value:
        return None
    best_score = config.fuzzy_threshold
    best: GroundingResult | None = None
    for word in words:
        score = _ratio(normalized_value, _norm_token(word.text, spec, norm_config))
        if score >= best_score:
            best_score = score
            best = _found(page, word.text, score, word.bbox)
    for token in page.text_layer.split():
        score = _ratio(normalized_value, _norm_token(token, spec, norm_config))
        if score >= best_score:
            best_score = score
            best = _found(page, token, score, None)
    return best


def _norm_token(token: str, spec: FieldSpec, norm_config: NormalizationConfig | None) -> str:
    return normalize(token, spec, norm_config)


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _match_words(words: list[OcrWord], predicate: _Predicate) -> tuple[BoundingBox, str] | None:
    """Find the shortest contiguous run of OCR words whose text satisfies ``predicate``.

    The shortest run is preferred so a single matching word is not widened to its
    neighbours. Returns the run's union bounding box and its joined text, or ``None``.
    """
    best: tuple[int, int] | None = None  # (start, end) of the shortest matching run
    for start in range(len(words)):
        parts: list[str] = []
        for end in range(start, len(words)):
            parts.append(words[end].text)
            if predicate(" ".join(parts).casefold()):
                if best is None or (end - start) < (best[1] - best[0]):
                    best = (start, end)
                break  # shortest run for this start; extending only lengthens it
    if best is None:
        return None
    run = words[best[0] : best[1] + 1]
    return _union_bbox(run), " ".join(w.text for w in run)


def _union_bbox(words: list[OcrWord]) -> BoundingBox:
    boxes = [w.bbox for w in words]
    return BoundingBox(
        x0=min(b.x0 for b in boxes),
        y0=min(b.y0 for b in boxes),
        x1=max(b.x1 for b in boxes),
        y1=max(b.y1 for b in boxes),
        space=boxes[0].space,
    )
