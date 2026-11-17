"""The Gmail intake orchestrator.

Turns a Gmail push notification (or a single message id) into accepted PDFs handed to the
core, recording an :class:`IntakeOutcome` for every message so nothing is dropped
silently. The flow per message:

1. Fetch the raw message and parse it (headers + attachments).
2. Skip if the message id was already processed (dedup).
3. Verify SPF/DKIM/DMARC from the headers; on failure → **quarantine** (stored).
4. Resolve the sender domain to a client bucket — honouring allow-listed forwarders;
   an unknown domain → **quarantine**.
5. For each attachment: inspect it in isolation; an unencrypted PDF not seen before is
   **handed off** to the core; anything else → **review queue**.
6. Mark the message processed and label it in Gmail.

Quarantine and review both persist the bytes to a ``BlobStore`` prefix first, so a human
can always retrieve what was held back.
"""

import asyncio
from dataclasses import dataclass, field

from pdf_extract_core.adapters.blob import BlobStore
from pdf_extract_core.adapters.record import RecordStore
from pdf_extract_core.adapters.review import ReviewItem, ReviewQueue
from pdf_extract_core.models.document import document_id
from pdf_extract_ingest_gmail.attachments import (
    DEFAULT_LIMITS,
    IsolationLimits,
    classify,
    probe_attachment,
)
from pdf_extract_ingest_gmail.config import IngestConfig
from pdf_extract_ingest_gmail.dedupe import Deduplicator
from pdf_extract_ingest_gmail.gmail_client import GmailClient
from pdf_extract_ingest_gmail.handoff import handoff_pdf
from pdf_extract_ingest_gmail.message import ParsedMessage, parse_message
from pdf_extract_ingest_gmail.models import (
    Attachment,
    AttachmentDisposition,
    AttachmentKind,
    AttachmentOutcome,
    IntakeOutcome,
    MessageDisposition,
)

# A review item for a whole unhandled attachment (vs. the core's per-field review items).
ATTACHMENT_REVIEW_FIELD = "__attachment__"


@dataclass(frozen=True)
class IntakeDeps:
    """The adapters, dedup and config one intake run needs."""

    gmail: GmailClient
    blob: BlobStore
    record: RecordStore
    review: ReviewQueue
    dedup: Deduplicator
    config: IngestConfig
    limits: IsolationLimits = field(default_factory=lambda: DEFAULT_LIMITS)


@dataclass(frozen=True)
class _Sender:
    address: str
    domain: str
    forwarded: bool


class GmailIntake:
    """Processes Gmail messages into accepted PDFs, quarantine and review."""

    def __init__(self, deps: IntakeDeps) -> None:
        self._deps = deps

    async def process_history(self, start_history_id: str) -> tuple[IntakeOutcome, ...]:
        """Process every message added since ``start_history_id``."""
        message_ids = await self._deps.gmail.history_list(start_history_id)
        outcomes = [await self.process_message(mid) for mid in message_ids]
        return tuple(outcomes)

    async def process_message(self, gmail_id: str) -> IntakeOutcome:
        """Fetch, verify, bucket and process one message by its Gmail id."""
        raw = await self._deps.gmail.get_message_raw(gmail_id)
        message = parse_message(raw, gmail_id=gmail_id)

        if await self._deps.dedup.message_seen(message.message_id):
            return IntakeOutcome(
                message_id=message.message_id,
                disposition=MessageDisposition.DUPLICATE,
                reason="message id already processed",
                sender=message.from_address,
                sender_domain=message.from_domain,
                auth=message.auth,
            )

        passed, reason = self._deps.config.auth_policy.evaluate(message.auth)
        if not passed:
            return await self._quarantine(gmail_id, message, raw, f"auth failed: {reason}")

        sender = self._resolve_sender(message)
        client_id = self._deps.config.client_for_domain(sender.domain)
        if client_id is None:
            return await self._quarantine(
                gmail_id, message, raw, f"unknown sender domain: {sender.domain}"
            )

        attachments = await self._process_attachments(gmail_id, message, client_id)
        await self._finish(gmail_id, message)
        return IntakeOutcome(
            message_id=message.message_id,
            disposition=MessageDisposition.PROCESSED,
            reason="processed",
            client_id=client_id,
            sender=sender.address,
            sender_domain=sender.domain,
            forwarded=sender.forwarded,
            auth=message.auth,
            attachments=attachments,
        )

    def _resolve_sender(self, message: ParsedMessage) -> _Sender:
        """Use the forwarded original sender only when the forwarder is allow-listed."""
        if (
            self._deps.config.is_forwarder(message.from_domain)
            and message.forwarded_from
            and message.forwarded_from_domain
        ):
            return _Sender(message.forwarded_from, message.forwarded_from_domain, forwarded=True)
        return _Sender(message.from_address, message.from_domain, forwarded=False)

    async def _process_attachments(
        self, gmail_id: str, message: ParsedMessage, client_id: str
    ) -> tuple[AttachmentOutcome, ...]:
        if not message.attachments:
            if message.has_pdf_link:
                return (await self._to_review_link(gmail_id, message),)
            return ()
        outcomes: list[AttachmentOutcome] = []
        for attachment in message.attachments:
            outcomes.append(await self._process_attachment(gmail_id, attachment, client_id))
        return tuple(outcomes)

    async def _process_attachment(
        self, gmail_id: str, attachment: Attachment, client_id: str
    ) -> AttachmentOutcome:
        probe = await asyncio.to_thread(probe_attachment, attachment.data, self._deps.limits)
        kind = classify(attachment, probe)
        if kind is not AttachmentKind.PDF:
            return await self._to_review(gmail_id, attachment, kind, probe.detail)

        doc_id = document_id(attachment.data)
        if await self._deps.dedup.document_seen(doc_id):
            return AttachmentOutcome(
                filename=attachment.filename,
                kind=kind,
                disposition=AttachmentDisposition.DUPLICATE,
                reason="pdf content hash already ingested",
                document_id=doc_id,
            )
        document = await handoff_pdf(
            attachment.data, client_id, blob=self._deps.blob, record=self._deps.record
        )
        return AttachmentOutcome(
            filename=attachment.filename,
            kind=kind,
            disposition=AttachmentDisposition.ACCEPTED,
            reason="accepted and handed off to the core",
            document_id=document.document_id,
            blob_key=document.pdf_key,
        )

    async def _to_review(
        self, gmail_id: str, attachment: Attachment, kind: AttachmentKind, detail: str
    ) -> AttachmentOutcome:
        key = self._safe_key(self._deps.config.review_prefix, gmail_id, attachment.filename)
        await self._deps.blob.put(key, attachment.data, attachment.content_type)
        await self._deps.review.enqueue(
            ReviewItem(
                item_id=f"{gmail_id}:{attachment.filename}",
                document_id=gmail_id,
                field_name=ATTACHMENT_REVIEW_FIELD,
                candidates=(attachment.filename,),
                crop_key=key,
            )
        )
        return AttachmentOutcome(
            filename=attachment.filename,
            kind=kind,
            disposition=AttachmentDisposition.REVIEW,
            reason=f"unhandled attachment ({kind.value}): {detail}",
            blob_key=key,
        )

    async def _to_review_link(self, gmail_id: str, message: ParsedMessage) -> AttachmentOutcome:
        await self._deps.review.enqueue(
            ReviewItem(
                item_id=f"{gmail_id}:link",
                document_id=gmail_id,
                field_name=ATTACHMENT_REVIEW_FIELD,
                candidates=(message.subject,),
            )
        )
        return AttachmentOutcome(
            filename=message.subject or "(linked pdf)",
            kind=AttachmentKind.LINK_ONLY,
            disposition=AttachmentDisposition.REVIEW,
            reason="pdf referenced by link, no attachment",
        )

    async def _quarantine(
        self, gmail_id: str, message: ParsedMessage, raw: bytes, reason: str
    ) -> IntakeOutcome:
        key = self._safe_key(self._deps.config.quarantine_prefix, gmail_id, "message.eml")
        await self._deps.blob.put(key, raw, "message/rfc822")
        await self._finish(gmail_id, message)
        return IntakeOutcome(
            message_id=message.message_id,
            disposition=MessageDisposition.QUARANTINED,
            reason=reason,
            sender=message.from_address,
            sender_domain=message.from_domain,
            auth=message.auth,
            quarantine_key=key,
        )

    async def _finish(self, gmail_id: str, message: ParsedMessage) -> None:
        """Mark the message processed (dedup) and label it in Gmail."""
        await self._deps.dedup.mark_message(message.message_id)
        label = self._deps.config.processed_label_id
        if label:
            await self._deps.gmail.modify_labels(gmail_id, add=(label,))

    @staticmethod
    def _safe_key(prefix: str, gmail_id: str, name: str) -> str:
        safe_name = name.replace("/", "_").replace("\\", "_") or "attachment"
        return f"{prefix}/{gmail_id}/{safe_name}"
