"""Tests for deterministic grounding: exact, normalized-token, fuzzy, and bboxes."""

from pdf_extract_core.grounding import GroundingConfig, ground
from pdf_extract_core.models.document import OcrResult, OcrWord, Page
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.models.schema import FieldSpec, FieldType, Normalization


def _bbox(x0: float) -> BoundingBox:
    return BoundingBox(x0=x0, y0=10.0, x1=x0 + 40.0, y1=28.0)


def _page(*, text_layer: str = "", words: tuple[OcrWord, ...] = ()) -> Page:
    return Page(
        page_number=3,
        image_key="k",
        image_width=1000,
        image_height=1400,
        dpi=200,
        text_layer=text_layer,
        ocr=OcrResult(words=words) if words else None,
    )


def _spec(rule: Normalization, ftype: FieldType = FieldType.STRING) -> FieldSpec:
    return FieldSpec(name="f", type=ftype, normalization=rule)


def test_exact_match_in_text_layer_has_no_bbox() -> None:
    page = _page(text_layer="Invoice INV-42 dated today")
    result = ground("INV-42", "inv-42", page, _spec(Normalization.TRIM_CASEFOLD))
    assert result.found is True
    assert result.page_number == 3
    assert result.bbox is None
    assert result.snippet == "INV-42"
    assert result.match_score == 1.0


def test_exact_match_in_ocr_words_carries_bbox() -> None:
    words = (
        OcrWord(text="Total:", bbox=_bbox(10), confidence=0.9),
        OcrWord(text="$1,250.00", bbox=_bbox(60), confidence=0.9),
    )
    page = _page(text_layer="", words=words)
    result = ground("$1,250.00", "1250", page, _spec(Normalization.CURRENCY, FieldType.CURRENCY))
    assert result.found is True
    assert result.bbox == _bbox(60)
    assert result.snippet == "$1,250.00"


def test_normalized_token_grounds_currency_despite_formatting() -> None:
    # The raw "1250" is not literally on the page, but the normalized value matches the
    # normalized page token "$1,250.00".
    words = (OcrWord(text="$1,250.00", bbox=_bbox(60), confidence=0.9),)
    page = _page(words=words)
    result = ground("1250", "1250", page, _spec(Normalization.CURRENCY, FieldType.CURRENCY))
    assert result.found is True
    assert result.bbox == _bbox(60)


def test_multi_word_exact_match_unions_bboxes() -> None:
    words = (
        OcrWord(text="Acme", bbox=_bbox(10), confidence=0.9),
        OcrWord(text="Corp", bbox=_bbox(60), confidence=0.9),
    )
    page = _page(words=words)
    result = ground("Acme Corp", "acme corp", page, _spec(Normalization.TRIM_CASEFOLD))
    assert result.found is True
    assert result.bbox is not None
    assert result.bbox.x0 == 10.0
    assert result.bbox.x1 == 100.0  # spans both words


def test_fuzzy_match_tolerates_ocr_noise() -> None:
    words = (OcrWord(text="Acme Corporatlon", bbox=_bbox(10), confidence=0.6),)
    page = _page(words=words)
    cfg = GroundingConfig(fuzzy_threshold=0.8)
    result = ground(
        "Acme Corporation", "acme corporation", page, _spec(Normalization.TRIM_CASEFOLD), cfg
    )
    assert result.found is True
    assert result.match_score is not None
    assert 0.8 <= result.match_score < 1.0


def test_fuzzy_disabled_rejects_noisy_match() -> None:
    words = (OcrWord(text="Acme Corporatlon", bbox=_bbox(10), confidence=0.6),)
    page = _page(words=words)
    cfg = GroundingConfig(enable_fuzzy=False)
    result = ground(
        "Acme Corporation", "acme corporation", page, _spec(Normalization.TRIM_CASEFOLD), cfg
    )
    assert result.found is False


def test_value_absent_is_not_found() -> None:
    page = _page(text_layer="nothing relevant here")
    result = ground("INV-99", "inv-99", page, _spec(Normalization.TRIM_CASEFOLD))
    assert result.found is False
    assert result.bbox is None
