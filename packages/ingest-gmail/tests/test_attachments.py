import resource
import time

import pytest

from pdf_extract_ingest_gmail.attachments import (
    IsolationError,
    IsolationLimits,
    _inspect_pdf_bytes,
    classify,
    probe_attachment,
    run_isolated,
)
from pdf_extract_ingest_gmail.models import Attachment, AttachmentKind, PdfProbe

VALID_PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"
ENCRYPTED_PDF = b"%PDF-1.4\ntrailer<</Root 1 0 R/Encrypt 9 0 R>>\n%%EOF"


# --- the pure inspector ----------------------------------------------------- #
def test_inspect_detects_valid_pdf() -> None:
    result = _inspect_pdf_bytes(VALID_PDF)
    assert result["is_pdf"] is True
    assert result["encrypted"] is False


def test_inspect_detects_encrypted_pdf() -> None:
    result = _inspect_pdf_bytes(ENCRYPTED_PDF)
    assert result["is_pdf"] is True
    assert result["encrypted"] is True


def test_inspect_rejects_non_pdf() -> None:
    result = _inspect_pdf_bytes(b"PK\x03\x04 zip bytes")
    assert result["is_pdf"] is False
    assert result["encrypted"] is False


def test_inspect_tolerates_leading_whitespace() -> None:
    assert _inspect_pdf_bytes(b"   \n%PDF-1.7 stuff")["is_pdf"] is True


# --- the isolated subprocess harness ---------------------------------------- #
def test_probe_runs_in_subprocess_and_matches_pure() -> None:
    probe = probe_attachment(VALID_PDF)
    assert probe == PdfProbe(ok=True, is_pdf=True, encrypted=False, detail="pdf")


def test_probe_encrypted() -> None:
    probe = probe_attachment(ENCRYPTED_PDF)
    assert probe.ok is True
    assert probe.is_pdf is True
    assert probe.encrypted is True


def _applied_limits(_: bytes) -> tuple[int, int]:
    return (
        resource.getrlimit(resource.RLIMIT_CPU)[0],
        resource.getrlimit(resource.RLIMIT_AS)[0],
    )


def test_run_isolated_applies_resource_limits() -> None:
    mem_bytes = 321 * 1024 * 1024
    limits = IsolationLimits(cpu_seconds=7, memory_bytes=mem_bytes, timeout_seconds=10)
    cpu, mem = run_isolated(_applied_limits, b"", limits)
    # CPU time is enforced on every platform.
    assert cpu == 7
    # Address space is enforced on Linux; macOS rejects RLIMIT_AS, leaving it unchanged.
    assert mem in (mem_bytes, resource.RLIM_INFINITY)


def _sleep_forever(_: bytes) -> int:
    time.sleep(30)
    return 0


def test_run_isolated_times_out() -> None:
    limits = IsolationLimits(timeout_seconds=0.5)
    with pytest.raises(IsolationError):
        run_isolated(_sleep_forever, b"", limits)


def _raise(_: bytes) -> int:
    raise ValueError("boom")


def test_run_isolated_surfaces_worker_error() -> None:
    with pytest.raises(IsolationError, match="boom"):
        run_isolated(_raise, b"")


def test_probe_timeout_yields_not_ok() -> None:
    probe = probe_attachment(b"anything", IsolationLimits(timeout_seconds=0.01))
    # Spawn + apply + inspect won't finish in 10ms, so the probe reports a failed probe.
    assert probe.ok is False
    assert probe.is_pdf is False


# --- classification --------------------------------------------------------- #
def _att(filename: str, content_type: str) -> Attachment:
    return Attachment(filename=filename, content_type=content_type, data=b"")


def test_classify_unencrypted_pdf_is_handled() -> None:
    kind = classify(_att("a.pdf", "application/pdf"), PdfProbe(ok=True, is_pdf=True))
    assert kind is AttachmentKind.PDF


def test_classify_encrypted_pdf() -> None:
    kind = classify(
        _att("a.pdf", "application/pdf"), PdfProbe(ok=True, is_pdf=True, encrypted=True)
    )
    assert kind is AttachmentKind.ENCRYPTED_PDF


def test_classify_zip() -> None:
    kind = classify(_att("a.zip", "application/zip"), PdfProbe(ok=True, is_pdf=False))
    assert kind is AttachmentKind.ZIP


def test_classify_image() -> None:
    kind = classify(_att("scan.png", "image/png"), PdfProbe(ok=True, is_pdf=False))
    assert kind is AttachmentKind.IMAGE


def test_classify_other() -> None:
    kind = classify(_att("notes.txt", "text/plain"), PdfProbe(ok=True, is_pdf=False))
    assert kind is AttachmentKind.OTHER


def test_classify_failed_probe_is_other() -> None:
    kind = classify(_att("a.pdf", "application/pdf"), PdfProbe(ok=False))
    assert kind is AttachmentKind.OTHER
