"""Typed results carried through Gmail intake.

Every message produces an :class:`IntakeOutcome` and every attachment an
:class:`AttachmentOutcome`, so nothing is ever dropped silently: an auth failure, an
unknown sender, a duplicate or an unhandled attachment each records *why*. All models are
frozen — intake decisions are facts, not mutable state.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class AuthStatus(StrEnum):
    """One method's result from an ``Authentication-Results`` header."""

    PASS = "pass"
    FAIL = "fail"
    SOFTFAIL = "softfail"
    NEUTRAL = "neutral"
    NONE = "none"
    TEMPERROR = "temperror"
    PERMERROR = "permerror"
    POLICY = "policy"
    UNKNOWN = "unknown"


class AuthResults(BaseModel):
    """SPF, DKIM and DMARC results extracted from the mail headers (not the From domain)."""

    model_config = ConfigDict(frozen=True)

    spf: AuthStatus = AuthStatus.NONE
    dkim: AuthStatus = AuthStatus.NONE
    dmarc: AuthStatus = AuthStatus.NONE
    raw: tuple[str, ...] = ()


class AttachmentKind(StrEnum):
    """What an attachment turned out to be once inspected in isolation."""

    PDF = "pdf"
    ENCRYPTED_PDF = "encrypted_pdf"
    ZIP = "zip"
    IMAGE = "image"
    LINK_ONLY = "link_only"
    OTHER = "other"


class Attachment(BaseModel):
    """One decoded MIME attachment: its declared name, type and raw bytes (untrusted)."""

    model_config = ConfigDict(frozen=True)

    filename: str
    content_type: str
    data: bytes


class PdfProbe(BaseModel):
    """Result of inspecting attachment bytes in an isolated subprocess.

    ``ok`` is ``False`` when the isolated inspector timed out, hit a resource limit or
    crashed — the bytes are then treated as untrusted-and-unhandled, never accepted.
    """

    model_config = ConfigDict(frozen=True)

    ok: bool = True
    is_pdf: bool = False
    encrypted: bool = False
    detail: str = ""


class MessageDisposition(StrEnum):
    """What intake did with a whole message."""

    PROCESSED = "processed"
    QUARANTINED = "quarantined"
    DUPLICATE = "duplicate"


class AttachmentDisposition(StrEnum):
    """What intake did with a single attachment."""

    ACCEPTED = "accepted"
    DUPLICATE = "duplicate"
    REVIEW = "review"


class AttachmentOutcome(BaseModel):
    """The recorded fate of one attachment."""

    model_config = ConfigDict(frozen=True)

    filename: str
    kind: AttachmentKind
    disposition: AttachmentDisposition
    reason: str
    document_id: str | None = None
    blob_key: str | None = None


class IntakeOutcome(BaseModel):
    """The recorded fate of one message and all of its attachments."""

    model_config = ConfigDict(frozen=True)

    message_id: str
    disposition: MessageDisposition
    reason: str
    client_id: str | None = None
    sender: str = ""
    sender_domain: str = ""
    forwarded: bool = False
    auth: AuthResults | None = None
    quarantine_key: str | None = None
    attachments: tuple[AttachmentOutcome, ...] = Field(default_factory=tuple)
