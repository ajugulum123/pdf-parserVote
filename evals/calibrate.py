"""Calibration entrypoint: ``uv run python evals/calibrate.py [--out DIR]``.

Thin shim over :func:`pdf_extract_evals.cli.calibrate_main`; see that module and
``evals/README.md``.
"""

import sys

from pdf_extract_evals.cli import calibrate_main

if __name__ == "__main__":
    sys.exit(calibrate_main())
