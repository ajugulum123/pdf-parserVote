"""Tests for the PyMuPDF feature extractor against the committed fixture PDFs."""

from pathlib import Path

import pytest

from pdf_extract_core.triage.pdfdoc import (
    extract_features,
    pymupdf_version,
    render_page_png,
)

_FIXTURES = Path(__file__).parent / "fixtures" / "triage"


def _pdf(name: str) -> bytes:
    return (_FIXTURES / f"{name}.pdf").read_bytes()


def test_pymupdf_version_reported() -> None:
    version = pymupdf_version()
    assert version.name == "pymupdf"
    assert version.version  # non-empty, e.g. "1.26.7"


def test_digital_page_has_decodable_text() -> None:
    (features,) = extract_features(_pdf("digital"))
    assert "Invoice" in features.text
    assert features.page_area > 0.0
    assert features.text_area > 0.0
    assert features.image_area == 0.0
    assert features.fonts  # at least one font
    assert all(font.decodable for font in features.fonts)  # base-14 helv decodes


def test_scanned_page_is_image_with_no_text() -> None:
    (features,) = extract_features(_pdf("scanned"))
    assert features.text.strip() == ""
    assert features.image_area > 0.0
    assert features.fonts == ()


def test_broken_encoding_page_has_cid_markers() -> None:
    (features,) = extract_features(_pdf("broken_encoding"))
    assert "cid:" in features.text


def test_mixed_has_two_pages() -> None:
    features = extract_features(_pdf("mixed"))
    assert [f.page_number for f in features] == [1, 2]
    assert "Invoice" in features[0].text
    assert features[1].text.strip() == ""


def test_render_flag_rasterizes_pages() -> None:
    without = extract_features(_pdf("digital"), render=False)
    assert without[0].image_png is None
    with_render = extract_features(_pdf("digital"), render=True, dpi=100)
    assert with_render[0].image_png is not None
    assert with_render[0].image_png[:8] == b"\x89PNG\r\n\x1a\n"


def test_render_page_png() -> None:
    png = render_page_png(_pdf("scanned"), 1, dpi=120)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_dpi_scales_pixel_dimensions() -> None:
    low = extract_features(_pdf("digital"), render=True, dpi=72)[0]
    high = extract_features(_pdf("digital"), render=True, dpi=200)[0]
    assert high.width_px > low.width_px
    assert high.height_px > low.height_px


@pytest.mark.parametrize("name", ["digital", "scanned", "broken_encoding", "mixed"])
def test_every_fixture_opens(name: str) -> None:
    features = extract_features(_pdf(name))
    assert features
    assert all(f.page_area > 0.0 for f in features)
