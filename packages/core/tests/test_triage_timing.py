"""Proof that Tier-1 triage of a page is a millisecond-scale operation (no OCR).

Timing tests are inherently environment-sensitive, so the bound is deliberately loose
(well above the ~0.2 ms observed locally) to stay stable on slow CI while still failing if
the no-OCR path regresses into the tens-of-milliseconds range.
"""

import statistics
import time
from pathlib import Path

from pdf_extract_core.triage import engine
from pdf_extract_core.triage.pdfdoc import extract_features

_FIXTURES = Path(__file__).parent / "fixtures" / "triage"


def test_tier1_triage_is_milliseconds() -> None:
    features = extract_features((_FIXTURES / "digital.pdf").read_bytes())[0]
    for _ in range(20):  # warm up
        engine.triage_features(features)

    samples = []
    for _ in range(500):
        start = time.perf_counter()
        engine.triage_features(features)
        samples.append((time.perf_counter() - start) * 1000.0)

    median_ms = statistics.median(samples)
    assert median_ms < 5.0, f"Tier-1 triage median {median_ms:.3f} ms is not sub-millisecond-scale"


def test_text_only_triage_is_milliseconds() -> None:
    text = "Invoice number INV-42 total amount due is 1250.00 net 30 days please remit"
    for _ in range(20):
        engine.triage_text(text)

    samples = []
    for _ in range(500):
        start = time.perf_counter()
        engine.triage_text(text)
        samples.append((time.perf_counter() - start) * 1000.0)

    assert statistics.median(samples) < 5.0
