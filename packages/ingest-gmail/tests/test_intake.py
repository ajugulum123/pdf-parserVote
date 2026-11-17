"""End-to-end intake against recorded Gmail fixtures — no mailbox, no network."""

import asyncio

from _intake_helpers import make_config, make_harness

from pdf_extract_core.models.document import document_id
from pdf_extract_ingest_gmail.intake import ATTACHMENT_REVIEW_FIELD
from pdf_extract_ingest_gmail.models import (
    AttachmentDisposition,
    AttachmentKind,
    IntakeOutcome,
    MessageDisposition,
)

# PDF_A from the fixtures generator — the bytes behind the accepted invoice.
PDF_A = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\nA"


def test_accepts_valid_pdf_and_labels_message() -> None:
    h = make_harness()
    outcome = asyncio.run(h.intake.process_message("gm-accept"))
    assert outcome.disposition is MessageDisposition.PROCESSED
    assert outcome.client_id == "acme"
    assert outcome.sender_domain == "acme-vendor.com"
    assert len(outcome.attachments) == 1

    att = outcome.attachments[0]
    assert att.kind is AttachmentKind.PDF
    assert att.disposition is AttachmentDisposition.ACCEPTED
    assert att.document_id == document_id(PDF_A)
    assert att.blob_key is not None

    # Handed off to the core: blob stored and Document persisted.
    assert asyncio.run(h.record.get_document(att.document_id)) is not None
    assert asyncio.run(h.blob.get(att.blob_key)) == PDF_A
    # Labeled processed in Gmail.
    assert h.gmail.labeled == [("gm-accept", (h.config.processed_label_id,), ())]


def test_auth_failure_is_quarantined_not_dropped() -> None:
    h = make_harness()
    outcome = asyncio.run(h.intake.process_message("gm-authfail"))
    assert outcome.disposition is MessageDisposition.QUARANTINED
    assert "auth failed" in outcome.reason
    assert outcome.quarantine_key is not None
    # The raw message is stored (retrievable), and no document was created.
    assert asyncio.run(h.blob.get(outcome.quarantine_key)).startswith(b"From:")
    assert asyncio.run(h.record.get_document(document_id(PDF_A))) is None


def test_unknown_domain_is_quarantined() -> None:
    h = make_harness()
    outcome = asyncio.run(h.intake.process_message("gm-unknown"))
    assert outcome.disposition is MessageDisposition.QUARANTINED
    assert "unknown sender domain" in outcome.reason


def test_forwarded_mail_buckets_by_original_sender() -> None:
    h = make_harness()
    outcome = asyncio.run(h.intake.process_message("gm-forwarded"))
    assert outcome.disposition is MessageDisposition.PROCESSED
    assert outcome.forwarded is True
    assert outcome.sender_domain == "acme-vendor.com"
    assert outcome.client_id == "acme"
    assert outcome.attachments[0].disposition is AttachmentDisposition.ACCEPTED


def test_forwarder_not_allowlisted_buckets_by_actual_sender() -> None:
    # Same forwarded message, but the forwarder domain is NOT allow-listed, and the
    # forwarder's own domain is not a known bucket → quarantine.
    config = make_config(forwarder_allowlist=frozenset())
    config = config.model_copy(update={"domain_buckets": {"acme-vendor.com": "acme"}})
    h = make_harness(config=config)
    outcome = asyncio.run(h.intake.process_message("gm-forwarded"))
    assert outcome.disposition is MessageDisposition.QUARANTINED
    assert "unknown sender domain: client-internal.com" in outcome.reason


def test_duplicate_message_id_is_skipped() -> None:
    h = make_harness()
    first = asyncio.run(h.intake.process_message("gm-accept"))
    assert first.disposition is MessageDisposition.PROCESSED
    second = asyncio.run(h.intake.process_message("gm-accept"))
    assert second.disposition is MessageDisposition.DUPLICATE
    # The duplicate is not labeled again (only the first processing labeled it).
    assert len(h.gmail.labeled) == 1


def test_duplicate_pdf_content_hash_is_skipped() -> None:
    h = make_harness()
    asyncio.run(h.intake.process_message("gm-accept"))
    # A different message carrying the same PDF bytes.
    outcome = asyncio.run(h.intake.process_message("gm-dupecontent"))
    assert outcome.disposition is MessageDisposition.PROCESSED
    att = outcome.attachments[0]
    assert att.disposition is AttachmentDisposition.DUPLICATE
    assert att.document_id == document_id(PDF_A)


def test_zip_attachment_routes_to_review() -> None:
    h = make_harness()
    outcome = asyncio.run(h.intake.process_message("gm-zip"))
    assert outcome.disposition is MessageDisposition.PROCESSED
    att = outcome.attachments[0]
    assert att.kind is AttachmentKind.ZIP
    assert att.disposition is AttachmentDisposition.REVIEW
    assert att.blob_key is not None
    assert len(h.review.enqueued) == 1
    assert h.review.enqueued[0].field_name == ATTACHMENT_REVIEW_FIELD
    assert asyncio.run(h.blob.get(att.blob_key)).startswith(b"PK")


def test_encrypted_pdf_routes_to_review() -> None:
    h = make_harness()
    outcome = asyncio.run(h.intake.process_message("gm-encrypted"))
    att = outcome.attachments[0]
    assert att.kind is AttachmentKind.ENCRYPTED_PDF
    assert att.disposition is AttachmentDisposition.REVIEW
    assert len(h.review.enqueued) == 1


def test_process_history_handles_each_added_message() -> None:
    h = make_harness()
    outcomes: tuple[IntakeOutcome, ...] = asyncio.run(h.intake.process_history("900000"))
    # history.json lists gm-accept then gm-zip.
    assert [o.message_id for o in outcomes] == ["accept@acme-vendor.com", "zip@acme-vendor.com"]
    assert outcomes[0].disposition is MessageDisposition.PROCESSED
    assert outcomes[1].attachments[0].disposition is AttachmentDisposition.REVIEW
