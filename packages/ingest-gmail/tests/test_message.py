from email.message import EmailMessage

from pdf_extract_ingest_gmail.message import parse_message
from pdf_extract_ingest_gmail.models import AuthStatus


def _build(
    *,
    sender: str = "Acme <billing@acme-vendor.com>",
    subject: str = "Invoice",
    message_id: str | None = "<m1@acme-vendor.com>",
    auth: str | None = "x; spf=pass; dkim=pass; dmarc=pass",
    headers: dict[str, str] | None = None,
    body: str = "Here is your invoice.",
    attachments: list[tuple[str, str, str, bytes]] | None = None,
) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["Subject"] = subject
    if message_id is not None:
        msg["Message-ID"] = message_id
    if auth is not None:
        msg["Authentication-Results"] = auth
    for name, value in (headers or {}).items():
        msg[name] = value
    msg.set_content(body)
    for filename, maintype, subtype, data in attachments or []:
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return msg.as_bytes()


def test_parses_sender_domain_subject_and_message_id() -> None:
    parsed = parse_message(_build())
    assert parsed.from_address == "billing@acme-vendor.com"
    assert parsed.from_domain == "acme-vendor.com"
    assert parsed.subject == "Invoice"
    assert parsed.message_id == "m1@acme-vendor.com"


def test_auth_results_come_from_header() -> None:
    parsed = parse_message(_build(auth="x; spf=fail; dkim=fail; dmarc=fail"))
    assert parsed.auth.spf is AuthStatus.FAIL
    assert parsed.auth.dmarc is AuthStatus.FAIL


def test_missing_message_id_falls_back_to_gmail_id() -> None:
    parsed = parse_message(_build(message_id=None), gmail_id="gm-xyz")
    assert parsed.message_id == "gm-xyz"


def test_extracts_pdf_attachment_bytes() -> None:
    parsed = parse_message(
        _build(attachments=[("invoice.pdf", "application", "pdf", b"%PDF-1.4 data")])
    )
    assert len(parsed.attachments) == 1
    att = parsed.attachments[0]
    assert att.filename == "invoice.pdf"
    assert att.content_type == "application/pdf"
    assert att.data == b"%PDF-1.4 data"


def test_detects_forwarded_sender_from_resent_from() -> None:
    parsed = parse_message(
        _build(
            sender="Mailroom <mailroom@client-internal.com>",
            headers={"Resent-From": "Acme <billing@acme-vendor.com>"},
        )
    )
    assert parsed.from_domain == "client-internal.com"
    assert parsed.forwarded_from == "billing@acme-vendor.com"
    assert parsed.forwarded_from_domain == "acme-vendor.com"


def test_detects_forwarded_sender_from_body_block() -> None:
    body = "---------- Forwarded message ---------\nFrom: Acme <billing@acme-vendor.com>\nDate: ..."
    parsed = parse_message(_build(sender="Mailroom <mailroom@client-internal.com>", body=body))
    assert parsed.forwarded_from == "billing@acme-vendor.com"


def test_no_forwarding_leaves_fields_none() -> None:
    parsed = parse_message(_build())
    assert parsed.forwarded_from is None
    assert parsed.forwarded_from_domain is None


def test_detects_pdf_link_when_no_attachment() -> None:
    parsed = parse_message(_build(body="Download it at https://files.example/invoice.pdf now"))
    assert parsed.attachments == ()
    assert parsed.has_pdf_link is True


def test_pdf_link_ignored_when_attachment_present() -> None:
    parsed = parse_message(
        _build(
            body="See https://files.example/invoice.pdf",
            attachments=[("invoice.pdf", "application", "pdf", b"%PDF-1.4")],
        )
    )
    assert parsed.has_pdf_link is False
