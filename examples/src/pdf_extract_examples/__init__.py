"""Runnable examples for pdf-extract.

Each module builds a :class:`~pdf_extract_core.FieldSchema`, wires the pipeline with the
shipped in-memory fakes (no API keys, no live network) and runs a document through it,
returning the real :class:`~pdf_extract_core.AuditRecord`:

- :mod:`pdf_extract_examples.quickstart` — the README quickstart (an invoice, core-only).
- :mod:`pdf_extract_examples.invoice` — the invoice schema with the deterministic
  ``InvoiceParser`` as the abstaining third voter.
- :mod:`pdf_extract_examples.contract` — a contract schema with no parser, showing the
  grounded two-LLM path and a judge escalation.
- :mod:`pdf_extract_examples.gmail_pipeline` — the minimal Gmail intake hand-off
  (``handoff_pdf``) feeding a prepared page into the core pipeline.

The fakes stand in for the OCR engine and the two LLM voters + judge so the examples are
deterministic; swap in the real adapter packages (see the repo README) to run for real.
"""

__version__ = "0.1.0"
