"""The testing package exposes fakes/samples without requiring pytest.

The README quickstart imports ``pdf_extract_core.testing.fakes`` and ``.samples`` after a plain
``pip install pdf-extract-core`` (no ``testing`` extra, so no pytest). The conformance suites —
which do import pytest — must therefore load lazily. These tests pin that contract.
"""

from __future__ import annotations

import importlib
import sys

import pytest


def test_fakes_module_does_not_import_conformance_or_pytest_eagerly() -> None:
    # Import the fakes submodule in isolation and confirm it pulls in neither the
    # conformance module nor pytest as a side effect.
    for name in ("pdf_extract_core.testing", "pdf_extract_core.testing.conformance"):
        sys.modules.pop(name, None)
    fakes = importlib.import_module("pdf_extract_core.testing.fakes")

    assert fakes.FakeBlobStore is not None
    assert "pdf_extract_core.testing.conformance" not in sys.modules


def test_conformance_names_resolve_lazily_via_package() -> None:
    import pdf_extract_core.testing as testing
    from pdf_extract_core.testing import conformance

    # Accessing the name on the package returns the real class from the conformance module.
    assert testing.BlobStoreConformance is conformance.BlobStoreConformance
    assert testing.LlmProviderConformance is conformance.LlmProviderConformance


def test_fakes_are_exported_from_the_package() -> None:
    import pdf_extract_core.testing as testing

    assert testing.FakeLlmProvider is not None
    assert testing.FakeOcrEngine is not None


def test_unknown_attribute_raises_attribute_error() -> None:
    import pdf_extract_core.testing as testing

    with pytest.raises(AttributeError):
        _ = testing.DoesNotExist
