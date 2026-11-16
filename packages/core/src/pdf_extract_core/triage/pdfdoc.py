"""The single PyMuPDF boundary: raw PDF bytes → per-page structural features.

Everything that touches the ``pymupdf`` (``fitz``) SDK lives here, so the rest of triage —
the checks, the scorer, the engine — stays library-agnostic and unit-testable against
plain data. A :class:`PdfPageFeatures` carries exactly the inputs the Tier 1 checks need
(text layer, page/text/image area, fonts) plus a lazy page-image renderer for Tier 2 OCR.

PyMuPDF is the pinned PDF library; :func:`pymupdf_version` reports it for the audit record.

Note on the font signal: a font is treated as decodable when it carries a ToUnicode map or
uses a standard predefined encoding (the base-14 standard fonts decode without an embedded
map). Embedding is recorded but is not on its own required, since it affects rendering
fidelity rather than text extraction.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import fitz

from pdf_extract_core.models.audit import ComponentVersion
from pdf_extract_core.triage.fonts import FontInfo

_STANDARD_ENCODINGS = frozenset(
    {
        "WinAnsiEncoding",
        "MacRomanEncoding",
        "StandardEncoding",
        "PDFDocEncoding",
        "MacExpertEncoding",
    }
)
_BASE14 = frozenset(
    name.casefold()
    for name in (
        "Helvetica",
        "Times-Roman",
        "Times",
        "Courier",
        "Symbol",
        "ZapfDingbats",
        "Arial",
        "TimesNewRoman",
        "CourierNew",
    )
)
_PDF_LIBRARY = "pymupdf"
_DEFAULT_DPI = 200


def pymupdf_version() -> ComponentVersion:
    """The pinned PyMuPDF binding version, for :class:`VersionInfo`."""
    return ComponentVersion(name=_PDF_LIBRARY, version=fitz.VersionBind)


@dataclass(frozen=True)
class PdfPageFeatures:
    """Structural features of one PDF page, independent of the PDF library."""

    page_number: int
    text: str
    page_area: float
    text_area: float
    image_area: float
    width_px: int
    height_px: int
    dpi: int
    fonts: tuple[FontInfo, ...] = field(default_factory=tuple)
    image_png: bytes | None = None  # rendered page image, when requested


def _is_standard(basefont: str, encoding: str) -> bool:
    base = basefont.split("+")[-1].casefold()  # strip subset prefix like "ABCDEF+"
    return encoding in _STANDARD_ENCODINGS or base in _BASE14


def _page_fonts(doc: "fitz.Document", page: "fitz.Page") -> tuple[FontInfo, ...]:
    fonts: list[FontInfo] = []
    for entry in page.get_fonts(full=True):
        xref, ext, _type, basefont, name = entry[0], entry[1], entry[2], entry[3], entry[4]
        encoding = entry[5] if len(entry) > 5 else ""
        has_tounicode = _has_tounicode(doc, xref)
        fonts.append(
            FontInfo(
                name=name or basefont,
                embedded=bool(ext),
                has_tounicode=has_tounicode or _is_standard(basefont, encoding),
            )
        )
    return tuple(fonts)


def _has_tounicode(doc: "fitz.Document", xref: int) -> bool:
    try:
        kind, _value = doc.xref_get_key(xref, "ToUnicode")
    except (ValueError, RuntimeError):
        return False
    return kind not in ("null", None, "")


def _areas(page: "fitz.Page") -> tuple[float, float]:
    """Return (text_area, image_area) in square points from the page's blocks."""
    text_area = 0.0
    image_area = 0.0
    blocks = page.get_text("dict").get("blocks", [])
    for block in blocks:
        x0, y0, x1, y1 = block.get("bbox", (0.0, 0.0, 0.0, 0.0))
        area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
        if block.get("type") == 1:
            image_area += area
        else:
            text_area += area
    return text_area, image_area


def _page_features(
    doc: "fitz.Document", index: int, page: "fitz.Page", *, dpi: int, render: bool
) -> PdfPageFeatures:
    rect = page.rect
    text_area, image_area = _areas(page)
    image_png: bytes | None = None
    width_px = round(rect.width * dpi / 72.0)
    height_px = round(rect.height * dpi / 72.0)
    if render:
        pixmap = page.get_pixmap(dpi=dpi)
        image_png = pixmap.tobytes("png")
        width_px, height_px = pixmap.width, pixmap.height
    return PdfPageFeatures(
        page_number=index + 1,
        text=page.get_text("text"),
        page_area=float(rect.width * rect.height),
        text_area=text_area,
        image_area=image_area,
        width_px=width_px,
        height_px=height_px,
        dpi=dpi,
        fonts=_page_fonts(doc, page),
        image_png=image_png,
    )


@contextmanager
def open_pdf(pdf_bytes: bytes) -> Iterator["fitz.Document"]:
    """Open PDF bytes as a PyMuPDF document, closing it on exit."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        yield doc
    finally:
        doc.close()


def extract_features(
    pdf_bytes: bytes, *, dpi: int = _DEFAULT_DPI, render: bool = False
) -> list[PdfPageFeatures]:
    """Extract per-page structural features from a PDF.

    ``render=True`` also rasterizes each page to PNG (``image_png``) for a Tier 2 OCR pass;
    leave it ``False`` for the fast Tier-1-only path.
    """
    with open_pdf(pdf_bytes) as doc:
        return [
            _page_features(doc, index, page, dpi=dpi, render=render)
            for index, page in enumerate(doc)
        ]


def render_page_png(pdf_bytes: bytes, page_number: int, *, dpi: int = _DEFAULT_DPI) -> bytes:
    """Rasterize one 1-indexed page of a PDF to PNG bytes."""
    with open_pdf(pdf_bytes) as doc:
        page = doc[page_number - 1]
        return bytes(page.get_pixmap(dpi=dpi).tobytes("png"))
