"""Tests for the Tier 1 font-decodability check."""

from pdf_extract_core.triage.fonts import FontInfo, fonts_missing_tounicode_share


def _font(*, embedded: bool, has_tounicode: bool) -> FontInfo:
    return FontInfo(name="F", embedded=embedded, has_tounicode=has_tounicode)


def test_decodable_requires_embed_and_tounicode() -> None:
    assert _font(embedded=True, has_tounicode=True).decodable
    assert not _font(embedded=True, has_tounicode=False).decodable
    assert not _font(embedded=False, has_tounicode=True).decodable


def test_share_empty_is_zero() -> None:
    assert fonts_missing_tounicode_share([]) == 0.0


def test_share_counts_undecodable_fonts() -> None:
    fonts = [
        _font(embedded=True, has_tounicode=True),
        _font(embedded=True, has_tounicode=False),
        _font(embedded=False, has_tounicode=False),
        _font(embedded=True, has_tounicode=True),
    ]
    assert fonts_missing_tounicode_share(fonts) == 0.5
