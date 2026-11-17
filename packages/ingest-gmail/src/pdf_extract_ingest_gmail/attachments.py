"""Inspect untrusted attachment bytes in an isolated, resource-limited subprocess.

Attachments arrive from the outside world and must be treated as hostile: a crafted file
can try to exhaust CPU or memory or crash a parser. So the actual inspection runs in a
**spawned** child process that first applies ``resource.setrlimit`` (CPU time and address
space) and is bounded by a wall-clock timeout; if it times out, hits a limit or crashes,
the bytes are treated as unhandled (routed to review), never accepted.

The inspection itself (:func:`_inspect_pdf_bytes`) is a pure, dependency-light sniff — is
this a PDF, and is it encrypted/password-protected — so it is cheap and separately
testable. Real page rendering happens later in the core pipeline, not here.
"""

import contextlib
import multiprocessing as mp
import queue
import resource
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from pdf_extract_ingest_gmail.models import Attachment, AttachmentKind, PdfProbe

_R = TypeVar("_R")

_MiB = 1024 * 1024


@dataclass(frozen=True)
class IsolationLimits:
    """Resource limits applied inside the inspection subprocess."""

    cpu_seconds: int = 10
    memory_bytes: int = 512 * _MiB
    timeout_seconds: float = 15.0


DEFAULT_LIMITS = IsolationLimits()


class IsolationError(RuntimeError):
    """The isolated worker crashed, timed out or produced no result."""


def _set_limit(which: int, value: int) -> None:
    """Lower a limit's soft value to ``value`` (capped to the inherited hard limit).

    Best-effort: some platforms (notably macOS for ``RLIMIT_AS``) reject a limit outright
    — the inspection is still bounded by the wall-clock timeout, and deployment runs on
    Linux where both the CPU and address-space limits apply.
    """
    _, hard = resource.getrlimit(which)
    capped = value if hard == resource.RLIM_INFINITY else min(value, hard)
    with contextlib.suppress(ValueError, OSError):  # pragma: no cover - platform-dependent
        resource.setrlimit(which, (capped, hard))


def _apply_limits(limits: IsolationLimits) -> None:
    _set_limit(resource.RLIMIT_CPU, limits.cpu_seconds)
    _set_limit(resource.RLIMIT_AS, limits.memory_bytes)


def _child(
    func: Callable[[bytes], _R],
    data: bytes,
    limits: IsolationLimits,
    out: "mp.Queue[tuple[str, object]]",
) -> None:  # pragma: no cover - runs in a separate process
    try:
        _apply_limits(limits)
        out.put(("ok", func(data)))
    except BaseException as exc:
        out.put(("error", f"{type(exc).__name__}: {exc}"))


def run_isolated(
    func: Callable[[bytes], _R], data: bytes, limits: IsolationLimits = DEFAULT_LIMITS
) -> _R:
    """Run ``func(data)`` in a resource-limited spawned subprocess and return its result.

    Raises :class:`IsolationError` on timeout, resource exhaustion, crash or a worker
    exception.
    """
    ctx = mp.get_context("spawn")
    out: mp.Queue[tuple[str, object]] = ctx.Queue()
    proc = ctx.Process(target=_child, args=(func, data, limits, out))
    proc.start()
    try:
        status, payload = out.get(timeout=limits.timeout_seconds)
    except queue.Empty:
        proc.terminate()
        proc.join(1.0)
        raise IsolationError("inspection timed out or was killed by a resource limit") from None
    finally:
        proc.join(1.0)
        if proc.is_alive():  # pragma: no cover - terminate is near-instant
            proc.terminate()
    if status == "error":
        raise IsolationError(str(payload))
    return payload  # type: ignore[return-value]


def _inspect_pdf_bytes(data: bytes) -> dict[str, object]:
    """Pure sniff: is ``data`` a PDF, and does it look encrypted/password-protected?

    Encryption is detected by an ``/Encrypt`` entry in the trailer dictionary — present in
    password-protected PDFs — without needing a full parser.
    """
    head = data[:1024].lstrip()
    is_pdf = head.startswith(b"%PDF-")
    encrypted = is_pdf and b"/Encrypt" in data
    detail = "pdf" if is_pdf else "not a pdf (missing %PDF- header)"
    if encrypted:
        detail = "encrypted pdf (/Encrypt present)"
    return {"is_pdf": is_pdf, "encrypted": encrypted, "detail": detail}


def probe_attachment(data: bytes, limits: IsolationLimits = DEFAULT_LIMITS) -> PdfProbe:
    """Probe attachment bytes in isolation; failure yields ``ok=False`` (→ unhandled)."""
    try:
        result = run_isolated(_inspect_pdf_bytes, data, limits)
    except IsolationError as exc:
        return PdfProbe(ok=False, detail=str(exc))
    return PdfProbe(
        ok=True,
        is_pdf=bool(result["is_pdf"]),
        encrypted=bool(result["encrypted"]),
        detail=str(result["detail"]),
    )


def classify(attachment: Attachment, probe: PdfProbe) -> AttachmentKind:
    """Decide what an attachment is from its probe and declared type.

    Only a probe-confirmed, unencrypted PDF is :attr:`AttachmentKind.PDF` (handled);
    everything else — encrypted PDFs, archives, images, or bytes the isolated probe could
    not clear — is an unhandled kind that routes to review.
    """
    if not probe.ok:
        return AttachmentKind.OTHER
    if probe.is_pdf:
        return AttachmentKind.ENCRYPTED_PDF if probe.encrypted else AttachmentKind.PDF
    ctype = attachment.content_type.lower()
    name = attachment.filename.lower()
    if ctype == "application/zip" or name.endswith(".zip"):
        return AttachmentKind.ZIP
    if ctype.startswith("image/") or name.endswith((".png", ".jpg", ".jpeg", ".tiff", ".tif")):
        return AttachmentKind.IMAGE
    return AttachmentKind.OTHER
