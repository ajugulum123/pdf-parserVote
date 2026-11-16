"""Generate the small triage fixture PDFs, committed alongside this script.

Run from the repo root with PyMuPDF available::

    uv run python packages/core/tests/fixtures/triage/make_fixtures.py

It writes four tiny PDFs next to this file, each exercising a different triage case:

* ``digital.pdf``        — one clean page with a real, decodable text layer.
* ``scanned.pdf``        — one page that is a rasterized image with no text layer.
* ``broken_encoding.pdf``— one page whose text layer is glyph-id/gibberish soup.
* ``mixed.pdf``          — a clean digital page followed by a scanned image page.

The outputs are deterministic and small; they are committed so tests need no PDF library
at collection time. Keep this generator in sync with the fixtures it produces.
"""

from pathlib import Path

import fitz

_HERE = Path(__file__).resolve().parent

_CLEAN_TEXT = (
    "Invoice number INV-2041 dated 2026-01-15 for client Acme Company.\n"
    "Description: consulting services for the month of January.\n"
    "Quantity 10 units at unit price 125.00 for a subtotal of 1250.00.\n"
    "Tax at the standard rate is 100.00 and the total amount due is 1350.00.\n"
    "Payment terms are net 30 days. Please remit payment to the account on file.\n"
    "Thank you for your business. Questions about this invoice to our billing team.\n"
)

# A text layer full of glyph-id markers and consonant gibberish: the signature of a PDF
# whose fonts could not be decoded to real Unicode.
_BROKEN_TEXT = (
    "(cid:34)(cid:12)(cid:87)(cid:3) (cid:45)(cid:9)(cid:120)(cid:7)\n"
    "xqzt wdfgh rrkln zxcvbn qwrtp lkjhgf mnbvcx plkjh zzxq wvfg\n"
    "(cid:19)(cid:201)(cid:5)(cid:66) brtsn vmkptz qxwj htlgf (cid:88)(cid:2)\n"
    "zzxqwv fghjkl mnbvcx qwrtyp lkjhgf (cid:14)(cid:77)(cid:3)(cid:91)\n"
)


def _page_rect() -> fitz.Rect:
    return fitz.paper_rect("letter")


def make_digital(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=_page_rect().width, height=_page_rect().height)
    page.insert_text((72, 96), _CLEAN_TEXT, fontname="helv", fontsize=12)
    doc.save(path, deflate=True)
    doc.close()


def make_broken_encoding(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=_page_rect().width, height=_page_rect().height)
    page.insert_text((72, 96), _BROKEN_TEXT, fontname="helv", fontsize=12)
    doc.save(path, deflate=True)
    doc.close()


def _rasterized_page(doc: fitz.Document, text: str) -> None:
    """Append a page that is a rasterized image of ``text`` (no real text layer)."""
    scratch = fitz.open()
    rect = _page_rect()
    src = scratch.new_page(width=rect.width, height=rect.height)
    src.insert_text((72, 96), text, fontname="helv", fontsize=14)
    pixmap = src.get_pixmap(dpi=110)
    png = pixmap.tobytes("png")
    scratch.close()
    page = doc.new_page(width=rect.width, height=rect.height)
    page.insert_image(page.rect, stream=png)


def make_scanned(path: Path) -> None:
    doc = fitz.open()
    _rasterized_page(doc, "SCANNED COPY\nInvoice total 1350.00 due net 30\nAcme Company")
    doc.save(path, deflate=True)
    doc.close()


def make_mixed(path: Path) -> None:
    doc = fitz.open()
    page = doc.new_page(width=_page_rect().width, height=_page_rect().height)
    page.insert_text((72, 96), _CLEAN_TEXT, fontname="helv", fontsize=12)
    _rasterized_page(doc, "SCANNED ATTACHMENT\nSupporting receipt image\nAmount 100.00")
    doc.save(path, deflate=True)
    doc.close()


def main() -> None:
    make_digital(_HERE / "digital.pdf")
    make_scanned(_HERE / "scanned.pdf")
    make_broken_encoding(_HERE / "broken_encoding.pdf")
    make_mixed(_HERE / "mixed.pdf")
    for pdf in sorted(_HERE.glob("*.pdf")):
        print(f"wrote {pdf.relative_to(_HERE.parents[3])} ({pdf.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
