"""Generate recorded Gmail API JSON fixtures for the intake tests.

Each message fixture mirrors a Gmail ``users.messages.get?format=raw`` response
(``{"id", "threadId", "labelIds", "raw"}`` with ``raw`` a base64url RFC822 body);
``history.json`` mirrors a ``users.history.list`` response. Run from the repo root:

    uv run python packages/ingest-gmail/tests/fixtures/gmail/make_fixtures.py

The committed ``*.json`` files are the fixtures the tests load; regenerate them with this
script when the scenarios change. No live mailbox or network is involved.
"""

import base64
import json
from email.message import EmailMessage
from pathlib import Path

HERE = Path(__file__).parent

# Minimal, distinct PDF bodies. The isolated probe only checks the %PDF- header and the
# absence of /Encrypt, so these need not be fully valid documents.
PDF_A = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\nA"
PDF_B = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\nB"
ENCRYPTED_PDF = b"%PDF-1.4\ntrailer<</Root 1 0 R/Encrypt 9 0 R>>\n%%EOF"
ZIP_BYTES = b"PK\x03\x04 not really a zip, just the signature"

AUTH_PASS = (
    "mx.google.com; spf=pass smtp.mailfrom=acme-vendor.com; "
    "dkim=pass header.i=@acme-vendor.com; dmarc=pass (p=REJECT) header.from=acme-vendor.com"
)
AUTH_FAIL = (
    "mx.google.com; spf=fail smtp.mailfrom=spoofer.example; "
    "dkim=fail header.i=@spoofer.example; dmarc=fail (p=REJECT) header.from=acme-vendor.com"
)
AUTH_PASS_FWD = (
    "mx.google.com; spf=pass smtp.mailfrom=client-internal.com; "
    "dkim=pass header.i=@client-internal.com; dmarc=pass header.from=client-internal.com"
)


def _message(
    *,
    sender: str,
    subject: str,
    message_id: str,
    auth: str,
    attachments: list[tuple[str, str, str, bytes]] | None = None,
    extra_headers: dict[str, str] | None = None,
    body: str = "Please find the invoice attached.",
) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "invoices@intake.example"
    msg["Subject"] = subject
    msg["Message-ID"] = message_id
    msg["Authentication-Results"] = auth
    for name, value in (extra_headers or {}).items():
        msg[name] = value
    msg.set_content(body)
    for filename, maintype, subtype, data in attachments or []:
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return msg.as_bytes()


def _write(name: str, gmail_id: str, raw: bytes) -> None:
    payload = {
        "id": gmail_id,
        "threadId": gmail_id,
        "labelIds": ["INBOX", "UNREAD"],
        "raw": base64.urlsafe_b64encode(raw).decode("ascii"),
    }
    (HERE / f"{name}.json").write_text(json.dumps(payload, indent=2) + "\n")


def main() -> None:
    _write(
        "accept",
        "gm-accept",
        _message(
            sender="Acme Billing <billing@acme-vendor.com>",
            subject="Invoice 1001",
            message_id="<accept@acme-vendor.com>",
            auth=AUTH_PASS,
            attachments=[("invoice-1001.pdf", "application", "pdf", PDF_A)],
        ),
    )
    _write(
        "authfail",
        "gm-authfail",
        _message(
            sender="Acme Billing <billing@acme-vendor.com>",
            subject="Invoice 1002",
            message_id="<authfail@acme-vendor.com>",
            auth=AUTH_FAIL,
            attachments=[("invoice-1002.pdf", "application", "pdf", PDF_A)],
        ),
    )
    _write(
        "forwarded",
        "gm-forwarded",
        _message(
            sender="Mailroom <mailroom@client-internal.com>",
            subject="Fwd: Invoice 1003",
            message_id="<forwarded@client-internal.com>",
            auth=AUTH_PASS_FWD,
            extra_headers={"Resent-From": "Acme Billing <billing@acme-vendor.com>"},
            attachments=[("invoice-1003.pdf", "application", "pdf", PDF_B)],
        ),
    )
    _write(
        "unknown",
        "gm-unknown",
        _message(
            sender="Stranger <hello@random-unknown.example>",
            subject="Invoice?",
            message_id="<unknown@random-unknown.example>",
            auth=(
                "mx.google.com; spf=pass smtp.mailfrom=random-unknown.example; "
                "dkim=pass header.i=@random-unknown.example; dmarc=pass "
                "header.from=random-unknown.example"
            ),
            attachments=[("invoice.pdf", "application", "pdf", PDF_A)],
        ),
    )
    _write(
        "zipattach",
        "gm-zip",
        _message(
            sender="Acme Billing <billing@acme-vendor.com>",
            subject="Invoices archive",
            message_id="<zip@acme-vendor.com>",
            auth=AUTH_PASS,
            attachments=[("invoices.zip", "application", "zip", ZIP_BYTES)],
        ),
    )
    _write(
        "encrypted",
        "gm-encrypted",
        _message(
            sender="Acme Billing <billing@acme-vendor.com>",
            subject="Protected invoice",
            message_id="<encrypted@acme-vendor.com>",
            auth=AUTH_PASS,
            attachments=[("secure.pdf", "application", "pdf", ENCRYPTED_PDF)],
        ),
    )
    _write(
        "dupecontent",
        "gm-dupecontent",
        _message(
            sender="Acme Billing <billing@acme-vendor.com>",
            subject="Invoice 1001 (resent)",
            message_id="<dupecontent@acme-vendor.com>",
            auth=AUTH_PASS,
            attachments=[("invoice-1001-again.pdf", "application", "pdf", PDF_A)],
        ),
    )
    history = {
        "historyId": "900100",
        "history": [
            {"id": "900090", "messagesAdded": [{"message": {"id": "gm-accept"}}]},
            {"id": "900095", "messagesAdded": [{"message": {"id": "gm-zip"}}]},
        ],
    }
    (HERE / "history.json").write_text(json.dumps(history, indent=2) + "\n")


if __name__ == "__main__":
    main()
