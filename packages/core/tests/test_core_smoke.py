import pdf_extract_core


def test_version_exposed() -> None:
    assert pdf_extract_core.__version__ == "0.0.0"
