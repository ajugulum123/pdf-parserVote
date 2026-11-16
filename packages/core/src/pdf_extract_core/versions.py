"""Capture the versions recorded in every audit record.

The core imports no OCR engine or PDF library directly, so it cannot query their
versions itself: adapters self-report them as :class:`ComponentVersion` values and the
model roles report :class:`ModelVersion` values. This module captures the Python
version and assembles those reports into a :class:`VersionInfo`.
"""

import platform
from collections.abc import Iterable

from pdf_extract_core.models.audit import ComponentVersion, ModelVersion, VersionInfo


def python_version() -> str:
    """Return the running Python version, e.g. ``3.11.8``."""
    return platform.python_version()


def capture_versions(
    *,
    pdf_library: ComponentVersion | None = None,
    ocr_engine: ComponentVersion | None = None,
    models: Iterable[ModelVersion] = (),
) -> VersionInfo:
    """Assemble a :class:`VersionInfo` from self-reported component and model versions."""
    return VersionInfo(
        python=python_version(),
        pdf_library=pdf_library,
        ocr_engine=ocr_engine,
        models=tuple(models),
    )
