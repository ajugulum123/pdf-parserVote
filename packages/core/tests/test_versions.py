import platform

from pdf_extract_core.models.audit import ComponentVersion, ModelVersion
from pdf_extract_core.versions import capture_versions, python_version


def test_python_version_matches_platform() -> None:
    assert python_version() == platform.python_version()


def test_capture_versions_defaults() -> None:
    info = capture_versions()
    assert info.python == platform.python_version()
    assert info.pdf_library is None
    assert info.ocr_engine is None
    assert info.models == ()


def test_capture_versions_records_components_and_models() -> None:
    info = capture_versions(
        pdf_library=ComponentVersion(name="pymupdf", version="1.24.0"),
        ocr_engine=ComponentVersion(name="tesseract", version="5.5.1"),
        models=[
            ModelVersion(
                role="judge",
                provider="anthropic",
                model_name="claude-opus-5-5",
                prompt_version="judge-v1",
            )
        ],
    )
    assert info.pdf_library is not None and info.pdf_library.version == "1.24.0"
    assert info.ocr_engine is not None and info.ocr_engine.name == "tesseract"
    assert info.models[0].role == "judge"
