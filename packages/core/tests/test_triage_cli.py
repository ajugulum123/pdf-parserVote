"""Tests for the ``triage`` CLI (Tier-1-only path, hermetic — no OCR binary needed)."""

import json
from pathlib import Path

import pytest

from pdf_extract_core.triage import cli

_FIXTURES = Path(__file__).parent / "fixtures" / "triage"


def test_json_output_for_mixed(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["--no-ocr", "--json", str(_FIXTURES / "mixed.pdf")])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert [page["page"] for page in payload] == [1, 2]
    assert payload[0]["band"] == "clean"
    assert payload[1]["band"] == "messy"
    assert "char_count" in payload[0]["signals"]


def test_text_output_lists_each_page(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["--no-ocr", str(_FIXTURES / "digital.pdf")])
    assert code == 0
    out = capsys.readouterr().out
    assert "page 1:" in out
    assert "CLEAN" in out
    assert "Tier 1 only" in out  # OCR note for the --no-ocr path
    assert "signals:" in out


def test_missing_file_returns_2(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["--no-ocr", str(_FIXTURES / "does-not-exist.pdf")])
    assert code == 2
    assert "no such file" in capsys.readouterr().err


def test_load_tesseract_never_raises() -> None:
    # Environment-dependent: returns an engine or None, but must not raise either way.
    result = cli._load_tesseract()
    assert result is None or hasattr(result, "engine_version")
