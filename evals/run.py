"""Eval runner entrypoint: ``uv run python evals/run.py [--out DIR] [--providers fake|real]``.

Thin shim over :func:`pdf_extract_evals.cli.run_main`; see that module and ``evals/README.md``.
"""

import sys

from pdf_extract_evals.cli import run_main

if __name__ == "__main__":
    sys.exit(run_main())
