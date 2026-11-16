"""Tests for the triage orchestration: Tier 1 vs Tier 2 escalation."""

import asyncio

from pdf_extract_core.models.audit import ComponentVersion
from pdf_extract_core.models.document import OcrResult, OcrWord, TriageBand
from pdf_extract_core.models.geometry import BoundingBox
from pdf_extract_core.triage import engine
from pdf_extract_core.triage.fonts import FontInfo
from pdf_extract_core.triage.pdfdoc import PdfPageFeatures
from pdf_extract_core.triage.scoring import TriageConfig


class CountingOcr:
    """An OcrEngine spy that counts calls and returns a configured result."""

    def __init__(self, result: OcrResult) -> None:
        self._result = result
        self.calls = 0

    def engine_version(self) -> ComponentVersion:
        return ComponentVersion(name="spy", version="0")

    async def ocr(self, page_image: bytes) -> OcrResult:
        self.calls += 1
        return self._result


def _ocr_text(text: str, confidence: float = 0.95) -> OcrResult:
    box = BoundingBox(x0=0.0, y0=0.0, x1=1.0, y1=1.0)
    return OcrResult(
        words=tuple(OcrWord(text=w, bbox=box, confidence=confidence) for w in text.split())
    )


def _features(text: str, *, image: bool, with_image_png: bool = True) -> PdfPageFeatures:
    fonts = () if not text else (FontInfo(name="helv", embedded=True, has_tounicode=True),)
    return PdfPageFeatures(
        page_number=1,
        text=text,
        page_area=1000.0,
        text_area=0.0 if image else 120.0,
        image_area=900.0 if image else 0.0,
        width_px=850,
        height_px=1100,
        dpi=200,
        fonts=fonts,
        image_png=b"\x89PNG-fake" if with_image_png else None,
    )


def test_triage_text_clean_and_messy() -> None:
    clean = engine.triage_text("Invoice number INV-42 total amount due 1250 net 30 days please")
    assert clean.band is TriageBand.CLEAN
    messy = engine.triage_text("xqzt wdfgh rrkln zxcvbn qwrtp lkjhgf mnbvcx plkjh zzxq")
    assert messy.band is TriageBand.MESSY


def test_triage_features_uses_structure() -> None:
    result = engine.triage_features(_features("", image=True))
    assert result.band is TriageBand.MESSY
    assert result.signals["image_text_ratio"] > 0.0


def test_triage_page_skips_ocr_when_confidently_clean() -> None:
    ocr = CountingOcr(_ocr_text("Invoice total 1250"))
    text = "Invoice number INV-42 total amount due 1250 net 30 days please"
    features = _features(text, image=False)
    result = asyncio.run(engine.triage_page(features, ocr=ocr))
    assert ocr.calls == 0
    assert result.band is TriageBand.CLEAN
    assert "ocr_mean_confidence" not in result.signals


def test_triage_page_runs_ocr_when_unsettled() -> None:
    ocr = CountingOcr(_ocr_text("totally different text here", confidence=0.3))
    features = _features("Invoice number INV-42 total due 1250", image=False)
    # A wide Tier-2 margin forces escalation regardless of the Tier-1 score.
    config = TriageConfig(tier2_margin=1.0)
    result = asyncio.run(engine.triage_page(features, ocr=ocr, config=config))
    assert ocr.calls == 1
    assert "ocr_mean_confidence" in result.signals
    assert "text_ocr_similarity" in result.signals
    # The OCR text disagrees with the text layer, pushing the score up.
    assert result.signals["text_ocr_similarity"] < 1.0


def test_triage_page_without_engine_returns_tier1() -> None:
    features = _features("Invoice number INV-42 total due 1250", image=False)
    config = TriageConfig(tier2_margin=1.0)
    result = asyncio.run(engine.triage_page(features, ocr=None, config=config))
    assert "ocr_mean_confidence" not in result.signals


def test_triage_page_without_image_skips_ocr() -> None:
    ocr = CountingOcr(_ocr_text("text"))
    features = _features("Invoice INV-42 total due 1250", image=False, with_image_png=False)
    config = TriageConfig(tier2_margin=1.0)
    result = asyncio.run(engine.triage_page(features, ocr=ocr, config=config))
    assert ocr.calls == 0
    assert "ocr_mean_confidence" not in result.signals
