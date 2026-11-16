"""End-to-end Tier 1 triage bands on the committed fixture PDFs."""

from pathlib import Path

import pytest

from pdf_extract_core.models.document import TriageBand
from pdf_extract_core.triage import engine
from pdf_extract_core.triage.pdfdoc import extract_features

_FIXTURES = Path(__file__).parent / "fixtures" / "triage"


def _bands(name: str) -> list[TriageBand]:
    pdf = (_FIXTURES / f"{name}.pdf").read_bytes()
    return [engine.triage_features(f).band for f in extract_features(pdf)]


def test_digital_is_clean() -> None:
    assert _bands("digital") == [TriageBand.CLEAN]


def test_scanned_is_messy() -> None:
    assert _bands("scanned") == [TriageBand.MESSY]


def test_broken_encoding_is_messy() -> None:
    assert _bands("broken_encoding") == [TriageBand.MESSY]


def test_mixed_is_clean_then_messy() -> None:
    assert _bands("mixed") == [TriageBand.CLEAN, TriageBand.MESSY]


@pytest.mark.parametrize(
    "name,expected",
    [
        ("digital", TriageBand.CLEAN),
        ("scanned", TriageBand.MESSY),
        ("broken_encoding", TriageBand.MESSY),
    ],
)
def test_first_page_band(name: str, expected: TriageBand) -> None:
    assert _bands(name)[0] is expected
