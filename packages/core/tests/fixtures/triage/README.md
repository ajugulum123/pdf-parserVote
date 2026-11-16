# Triage fixture PDFs

Four tiny, committed PDFs exercising the Phase 2 page-triage cases, plus the deterministic
generator that produces them.

| File | Case | Expected band(s) |
| --- | --- | --- |
| `digital.pdf` | one clean page with a real, decodable text layer | `clean` |
| `scanned.pdf` | one page that is a rasterized image, no text layer | `messy` |
| `broken_encoding.pdf` | one page whose text layer is glyph-id / gibberish soup | `messy` |
| `mixed.pdf` | a clean digital page followed by a scanned image page | `clean`, `messy` |

Regenerate them (requires PyMuPDF) with:

```
uv run python packages/core/tests/fixtures/triage/make_fixtures.py
```

Keep `make_fixtures.py` and these outputs in sync. The PDFs are committed so the test suite
needs no PDF library at collection time; the tests that read them still require PyMuPDF at
run time (it is a core dependency).
