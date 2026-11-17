"""Vercel Python Function entry point for the pdf-extract core HTTP service.

The Vercel Python runtime imports this module (configured at ``api/index.py`` relative to
the Vercel Root Directory ``packages/service-api`` in ``deploy/vercel/vercel.json``) and
serves the module-level ASGI ``app``. All routing and business logic live in
:mod:`pdf_extract_service` and :mod:`pdf_extract_core`; this file is only the platform entry
seam, so it carries no logic of its own.
"""

from pdf_extract_service import create_app

# Built once per cold start; each instance gets a fresh in-process RunManager, matching how
# `pdf_extract_service.app.serve` and the test client build the app.
app = create_app()

__all__ = ["app"]
