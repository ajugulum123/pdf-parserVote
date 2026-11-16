# pdf-extract-ocr-tesseract

A Tesseract-backed `OcrEngine` adapter for the pdf-extract pipeline. It conforms
structurally to `pdf_extract_core.adapters.ocr.OcrEngine`; the core imports no OCR SDK.

## What it does

Given encoded page-image bytes, it runs the Tesseract binary (`tesseract stdin stdout
tsv`), parses word-level TSV, and returns an `OcrResult` of words with `image_px`
bounding boxes and confidences in `[0.0, 1.0]`. Tesseract's word boxes are already pixels
on the rendered page with a top-left origin — the core's `image_px` space — so no
coordinate conversion is needed. `engine_version()` self-reports
`ComponentVersion(name="tesseract", version=...)` so the exact engine version is pinned
into every audit record.

Recognition is CPU-bound, so `ocr()` runs the blocking call under `asyncio.to_thread`.

## What it needs

- The **Tesseract binary** installed on the host (developed against `tesseract 5.5.1`).
  The path is resolved as: explicit `cmd=` argument → `TESSERACT_CMD` environment variable
  → `tesseract` on `PATH`. No secrets are read.
- `pdf-extract-core` (workspace dependency). No third-party OCR SDK; runtime code uses only
  the standard library plus the core domain types.

## Usage

```python
from pdf_extract_ocr_tesseract import TesseractOcrEngine

engine = TesseractOcrEngine()  # honours TESSERACT_CMD
result = await engine.ocr(page_png_bytes)
version = engine.engine_version()  # -> ComponentVersion(name="tesseract", ...)
```

## Tests

`tesseract_available()` gates the binary-dependent tests, which skip cleanly when Tesseract
is absent; the TSV/version parsers are tested as pure functions and always run.

The fixture `tests/fixtures/sample_line.png` renders `INVOICE 12345` and is committed (not
regenerated at test time) so the OCR input is byte-identical on every machine. It was
produced once, offline, with Pillow:

```python
from PIL import Image, ImageDraw, ImageFont

img = Image.new("L", (520, 120), color=255)
ImageDraw.Draw(img).text((20, 25), "INVOICE 12345", fill=0, font=ImageFont.load_default(size=64))
img.save("tests/fixtures/sample_line.png", optimize=True)
```
