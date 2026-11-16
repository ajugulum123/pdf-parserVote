"""Unit tests for the pure TSV and version parsers (no Tesseract binary required)."""

import pytest

from pdf_extract_core.models.geometry import CoordSpace
from pdf_extract_ocr_tesseract import (
    ENV_TESSERACT_CMD,
    parse_tesseract_version,
    parse_tsv,
    resolve_cmd,
)

_HEADER = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
)


def _row(level: int, left: int, top: int, width: int, height: int, conf: str, text: str) -> str:
    return "\t".join(
        [
            str(level),
            "1",
            "1",
            "1",
            "1",
            "1",
            str(left),
            str(top),
            str(width),
            str(height),
            conf,
            text,
        ]
    )


def test_parse_tsv_extracts_words_boxes_and_confidence() -> None:
    tsv = "\n".join(
        [
            _HEADER,
            _row(1, 0, 0, 500, 100, "-1", ""),  # page level, ignored
            _row(5, 26, 43, 241, 46, "95.25", "INVOICE"),
            _row(5, 290, 43, 174, 46, "96.0", "12345"),
        ]
    )
    words = parse_tsv(tsv)

    assert [w.text for w in words] == ["INVOICE", "12345"]
    first = words[0]
    assert first.bbox.space is CoordSpace.IMAGE_PX
    assert (first.bbox.x0, first.bbox.y0, first.bbox.x1, first.bbox.y1) == (26.0, 43.0, 267.0, 89.0)
    assert first.confidence == pytest.approx(0.9525)


def test_parse_tsv_skips_empty_text_and_negative_confidence() -> None:
    tsv = "\n".join(
        [
            _HEADER,
            _row(5, 0, 0, 10, 10, "-1", "ghost"),  # conf < 0 -> dropped
            _row(5, 0, 0, 10, 10, "90.0", "   "),  # blank text -> dropped
            _row(4, 0, 0, 10, 10, "99.0", "line"),  # not word level -> dropped
            _row(5, 1, 2, 3, 4, "88.0", "keep"),
        ]
    )
    words = parse_tsv(tsv)

    assert len(words) == 1
    assert words[0].text == "keep"


def test_parse_tsv_clamps_confidence_into_unit_range() -> None:
    tsv = "\n".join([_HEADER, _row(5, 0, 0, 10, 10, "100.0", "x")])
    assert parse_tsv(tsv)[0].confidence == 1.0


def test_parse_tsv_empty_input_yields_no_words() -> None:
    assert parse_tsv(_HEADER + "\n") == ()


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("tesseract 5.5.1\n leptonica-1.86.0\n", "5.5.1"),
        ("tesseract v5.3.4.20240503\n", "5.3.4.20240503"),
    ],
)
def test_parse_tesseract_version(output: str, expected: str) -> None:
    assert parse_tesseract_version(output) == expected


def test_parse_tesseract_version_rejects_unparseable_output() -> None:
    with pytest.raises(ValueError, match="could not parse"):
        parse_tesseract_version("not a version banner")


def test_resolve_cmd_prefers_explicit_then_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_TESSERACT_CMD, "/env/tesseract")
    assert resolve_cmd("/explicit/tesseract") == "/explicit/tesseract"
    assert resolve_cmd() == "/env/tesseract"
    monkeypatch.delenv(ENV_TESSERACT_CMD, raising=False)
    assert resolve_cmd() == "tesseract"
