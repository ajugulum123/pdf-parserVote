"""``triage <pdf>`` — print each page's band and the signals behind it.

Reads a PDF, extracts Tier 1 structural features via :mod:`pdf_extract_core.triage.pdfdoc`,
and prints a per-page band and score. For pages Tier 1 does not settle it runs an OCR-backed
Tier 2 pass, using the Tesseract adapter **when it is installed** — the adapter is imported
lazily inside this CLI, never by the core, so the core keeps no dependency on it. ``--no-ocr``
forces the fast Tier-1-only path (and prints no OCR note).

This module reads no secrets; the Tesseract adapter honors ``TESSERACT_CMD`` itself.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from pdf_extract_core.adapters.ocr import OcrEngine
from pdf_extract_core.models.document import TriageResult
from pdf_extract_core.triage import engine
from pdf_extract_core.triage.pdfdoc import PdfPageFeatures, extract_features, pymupdf_version
from pdf_extract_core.triage.scoring import TriageConfig


def _load_tesseract() -> OcrEngine | None:
    """Return a Tesseract OCR engine if the adapter and binary are available, else None.

    The adapter (``pdf-extract-ocr-tesseract``) lives in its own package and is imported
    lazily here, so the core never depends on it. It exposes ``tesseract_available()`` to
    probe for the binary without raising.
    """
    try:
        from pdf_extract_ocr_tesseract import TesseractOcrEngine, tesseract_available
    except ImportError:
        return None
    if not tesseract_available():
        return None
    return TesseractOcrEngine()


async def _triage_pages(
    features: Sequence[PdfPageFeatures], ocr: OcrEngine | None, config: TriageConfig
) -> list[TriageResult]:
    return await asyncio.gather(
        *(engine.triage_page(page, ocr=ocr, config=config) for page in features)
    )


def _format_text(results: Sequence[TriageResult], *, ocr_available: bool) -> str:
    lines = [f"pdf-library: {pymupdf_version().name} {pymupdf_version().version}"]
    lines.append(f"ocr: {'available' if ocr_available else 'not available (Tier 1 only)'}")
    for index, result in enumerate(results, start=1):
        signal_str = "  ".join(
            f"{name}={value:.3f}" for name, value in sorted(result.signals.items())
        )
        lines.append(f"page {index}: {result.band.value.upper():9s} score={result.score:.3f}")
        lines.append(f"    {result.reason}")
        if signal_str:
            lines.append(f"    signals: {signal_str}")
    return "\n".join(lines)


def _format_json(results: Sequence[TriageResult]) -> str:
    payload = [
        {
            "page": index,
            "band": result.band.value,
            "score": round(result.score, 6),
            "reason": result.reason,
            "signals": {name: round(value, 6) for name, value in result.signals.items()},
        }
        for index, result in enumerate(results, start=1)
    ]
    return json.dumps(payload, indent=2)


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``triage`` console script."""
    parser = argparse.ArgumentParser(
        prog="triage", description="Label each PDF page clean / messy / uncertain."
    )
    parser.add_argument("pdf", type=Path, help="path to the PDF to triage")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument(
        "--no-ocr", action="store_true", help="Tier 1 only; never run OCR (the fast path)"
    )
    parser.add_argument("--dpi", type=int, default=200, help="render DPI for Tier 2 OCR")
    args = parser.parse_args(argv)

    if not args.pdf.is_file():
        print(f"triage: no such file: {args.pdf}", file=sys.stderr)
        return 2

    pdf_bytes = args.pdf.read_bytes()
    ocr = None if args.no_ocr else _load_tesseract()
    features = extract_features(pdf_bytes, dpi=args.dpi, render=ocr is not None)
    config = TriageConfig()
    results = asyncio.run(_triage_pages(features, ocr, config))

    output = (
        _format_json(results) if args.json else _format_text(results, ocr_available=ocr is not None)
    )
    print(output)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
