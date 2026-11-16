"""A Tesseract-backed :class:`~pdf_extract_core.adapters.ocr.OcrEngine`.

The adapter drives the Tesseract binary directly (``tesseract stdin stdout tsv``): it
streams the encoded page image on stdin and parses word-level TSV from stdout, so no
third-party OCR SDK is imported. Recognition is CPU-bound, so :meth:`TesseractOcrEngine.ocr`
runs the blocking call under :func:`asyncio.to_thread`. The engine name and exact version
are self-reported as a :class:`~pdf_extract_core.models.audit.ComponentVersion` so they can
be pinned into every audit record.

Tesseract word boxes are already pixels on the rendered page image with a top-left origin,
which is exactly the core's ``image_px`` coordinate space, so no conversion is needed. The
binary path honours the ``TESSERACT_CMD`` environment variable; nothing here reads secrets.
"""

import asyncio
import os
import re
import shutil
import subprocess
from collections.abc import Sequence

from pdf_extract_core.models.audit import ComponentVersion
from pdf_extract_core.models.document import OcrResult, OcrWord
from pdf_extract_core.models.geometry import BoundingBox, CoordSpace

ENGINE_NAME = "tesseract"
ENV_TESSERACT_CMD = "TESSERACT_CMD"
_DEFAULT_CMD = "tesseract"
_DEFAULT_LANG = "eng"

# Word level in Tesseract's TSV hierarchy (page > block > para > line > word).
_WORD_LEVEL = 5
_TSV_COLUMNS = 12
_VERSION_RE = re.compile(r"tesseract\s+v?(\S+)", re.IGNORECASE)


def resolve_cmd(cmd: str | None = None) -> str:
    """Resolve the Tesseract binary: explicit ``cmd``, else ``TESSERACT_CMD``, else PATH."""
    return cmd or os.environ.get(ENV_TESSERACT_CMD) or _DEFAULT_CMD


def tesseract_available(cmd: str | None = None) -> bool:
    """Return whether the resolved Tesseract binary can be found and run."""
    resolved = resolve_cmd(cmd)
    if shutil.which(resolved) is None and not os.path.isfile(resolved):
        return False
    try:
        subprocess.run([resolved, "--version"], capture_output=True, check=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def parse_tesseract_version(version_output: str) -> str:
    """Extract the version string (e.g. ``5.5.1``) from ``tesseract --version`` output."""
    match = _VERSION_RE.search(version_output)
    if match is None:
        raise ValueError(f"could not parse Tesseract version from: {version_output!r}")
    return match.group(1)


def parse_tsv(tsv_output: str) -> tuple[OcrWord, ...]:
    """Parse Tesseract word-level TSV into :class:`OcrWord` values in reading order.

    Keeps word-level rows that carry non-empty text and a non-negative confidence; each
    becomes an ``image_px`` box ``(left, top, left+width, top+height)`` with confidence
    scaled from Tesseract's 0-100 scale into ``[0.0, 1.0]``.
    """
    words: list[OcrWord] = []
    for line in tsv_output.splitlines()[1:]:  # first line is the TSV header
        columns = line.split("\t")
        if len(columns) < _TSV_COLUMNS:
            continue
        if int(columns[0]) != _WORD_LEVEL:
            continue
        text = columns[11]
        if not text.strip():
            continue
        confidence = float(columns[10])
        if confidence < 0:
            continue
        left, top, width, height = (int(columns[i]) for i in (6, 7, 8, 9))
        words.append(
            OcrWord(
                text=text,
                bbox=BoundingBox(
                    x0=float(left),
                    y0=float(top),
                    x1=float(left + width),
                    y1=float(top + height),
                    space=CoordSpace.IMAGE_PX,
                ),
                confidence=min(confidence, 100.0) / 100.0,
            )
        )
    return tuple(words)


class TesseractOcrEngine:
    """An :class:`OcrEngine` that recognizes page images with the Tesseract binary."""

    def __init__(
        self,
        *,
        cmd: str | None = None,
        lang: str = _DEFAULT_LANG,
        extra_args: Sequence[str] = (),
        timeout: float = 120.0,
    ) -> None:
        self._cmd = resolve_cmd(cmd)
        self._lang = lang
        self._extra_args = tuple(extra_args)
        self._timeout = timeout
        self._version: str | None = None

    @property
    def command(self) -> str:
        """The resolved Tesseract binary path or name."""
        return self._cmd

    def engine_version(self) -> ComponentVersion:
        """Report the engine name and pinned Tesseract version for the audit record."""
        if self._version is None:
            output = self._run(["--version"])
            self._version = parse_tesseract_version(output)
        return ComponentVersion(name=ENGINE_NAME, version=self._version)

    async def ocr(self, page_image: bytes) -> OcrResult:
        """Recognize ``page_image`` into an :class:`OcrResult` off the event loop."""
        return await asyncio.to_thread(self._ocr_sync, page_image)

    def _ocr_sync(self, page_image: bytes) -> OcrResult:
        tsv = self._run(
            ["stdin", "stdout", "-l", self._lang, *self._extra_args, "tsv"],
            stdin=page_image,
        )
        return OcrResult(words=parse_tsv(tsv))

    def _run(self, args: Sequence[str], *, stdin: bytes | None = None) -> str:
        completed = subprocess.run(
            [self._cmd, *args],
            input=stdin,
            capture_output=True,
            check=True,
            timeout=self._timeout,
        )
        # Tesseract writes the version banner to stdout on some builds and stderr on
        # others; TSV always goes to stdout. Prefer stdout, fall back to stderr.
        return (completed.stdout or completed.stderr).decode("utf-8", errors="replace")
