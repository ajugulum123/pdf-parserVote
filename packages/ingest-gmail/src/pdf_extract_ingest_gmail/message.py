"""Parse a raw RFC822 message into a typed :class:`ParsedMessage`.

Uses only the stdlib ``email`` package (modern ``policy.default``). The message body and
attachments are **untrusted data**: we read headers and decode attachment bytes, but never
execute or interpret anything from them. Forwarded mail is handled by detecting the
original sender from forwarding headers or a forwarded header block in the body; intake
decides whether to trust it based on the configured forwarder allow-list.
"""

import re
from email import message_from_bytes, policy
from email.message import EmailMessage
from email.utils import getaddresses, parseaddr

from pydantic import BaseModel, ConfigDict, Field

from pdf_extract_ingest_gmail.auth import parse_authentication_results
from pdf_extract_ingest_gmail.models import Attachment, AuthResults

# A forwarded block, as Gmail/Outlook inline it, e.g. "From: Jane <jane@acme.com>".
_FORWARDED_FROM_RE = re.compile(r"^\s*From:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
# A link to a PDF in the body when no attachment is present.
_PDF_LINK_RE = re.compile(r"https?://\S+\.pdf\b", re.IGNORECASE)


class ParsedMessage(BaseModel):
    """The headers, auth results and decoded attachments of one email."""

    model_config = ConfigDict(frozen=True)

    message_id: str
    from_address: str
    from_domain: str
    subject: str = ""
    auth: AuthResults
    forwarded_from: str | None = None
    forwarded_from_domain: str | None = None
    attachments: tuple[Attachment, ...] = Field(default_factory=tuple)
    has_pdf_link: bool = False


def _domain_of(address: str) -> str:
    _, _, domain = address.partition("@")
    return domain.strip().lower()


def _detect_forwarded_sender(msg: EmailMessage) -> str | None:
    """Best-effort original sender for forwarded mail (headers first, then body)."""
    for header in ("Resent-From", "X-Forwarded-From", "X-Original-From", "X-Original-Sender"):
        value = msg.get(header)
        if value:
            _, address = parseaddr(str(value))
            if "@" in address:
                return address.lower()
    for _, address in getaddresses(msg.get_all("X-Forwarded-For", [])):
        if "@" in address:
            return address.lower()
    body = _text_body(msg)
    match = _FORWARDED_FROM_RE.search(body)
    if match:
        _, address = parseaddr(match.group(1))
        if "@" in address:
            return address.lower()
    return None


def _text_body(msg: EmailMessage) -> str:
    """Return the plain-text body (first text/plain part), or the HTML as a fallback."""
    try:
        part = msg.get_body(preferencelist=("plain", "html"))
    except Exception:  # pragma: no cover - defensive against malformed MIME
        part = None
    if part is None:
        return ""
    try:
        content = part.get_content()
    except Exception:  # pragma: no cover - undecodable payloads are treated as empty
        return ""
    return content if isinstance(content, str) else ""


def _attachments(msg: EmailMessage) -> tuple[Attachment, ...]:
    out: list[Attachment] = []
    for part in msg.iter_attachments():
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        out.append(
            Attachment(
                filename=part.get_filename() or "attachment",
                content_type=part.get_content_type(),
                data=bytes(payload),
            )
        )
    return tuple(out)


def parse_message(raw: bytes, *, gmail_id: str = "") -> ParsedMessage:
    """Parse raw RFC822 ``bytes`` (e.g. a Gmail ``format=raw`` body) into a message."""
    msg = message_from_bytes(raw, policy=policy.default)
    if not isinstance(msg, EmailMessage):  # pragma: no cover - policy.default yields EmailMessage
        raise TypeError("expected an EmailMessage")

    _, from_address = parseaddr(msg.get("From", ""))
    from_address = from_address.lower()
    header_mid = str(msg.get("Message-ID", "")).strip().strip("<>")
    forwarded = _detect_forwarded_sender(msg)
    attachments = _attachments(msg)
    has_pdf_link = not attachments and bool(_PDF_LINK_RE.search(_text_body(msg)))

    return ParsedMessage(
        message_id=header_mid or gmail_id,
        from_address=from_address,
        from_domain=_domain_of(from_address),
        subject=str(msg.get("Subject", "")),
        auth=parse_authentication_results(msg.get_all("Authentication-Results", [])),
        forwarded_from=forwarded,
        forwarded_from_domain=_domain_of(forwarded) if forwarded else None,
        attachments=attachments,
        has_pdf_link=has_pdf_link,
    )
