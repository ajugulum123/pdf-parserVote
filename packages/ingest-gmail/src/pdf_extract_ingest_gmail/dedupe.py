"""Deduplication by message ID and by PDF content hash.

A message can arrive more than once (a redelivered push notification, a re-forward), and
the same PDF can arrive under different messages. We dedupe both ways:

* **Message ID** — a :class:`ProcessedLog` records the RFC822 ``Message-ID`` of every
  message we finish. A ships-with :class:`InMemoryProcessedLog` is non-durable (fine for
  tests and single-process runs); deployment backs the protocol with Supabase.
* **PDF content hash** — the core ``RecordStore`` already keys documents by
  ``document_id`` (the SHA-256 of the PDF), so an existing document means we have seen
  these exact bytes before.
"""

from typing import Protocol, runtime_checkable

from pdf_extract_core.adapters.record import RecordStore


@runtime_checkable
class ProcessedLog(Protocol):
    """Records which message IDs have already been processed."""

    async def was_processed(self, message_id: str) -> bool:
        """Return whether ``message_id`` has been marked processed."""
        ...

    async def mark_processed(self, message_id: str) -> None:
        """Mark ``message_id`` as processed."""
        ...


class InMemoryProcessedLog:
    """A non-durable :class:`ProcessedLog` (a process-local set). Not for production."""

    def __init__(self) -> None:
        self._seen: set[str] = set()

    async def was_processed(self, message_id: str) -> bool:
        return message_id in self._seen

    async def mark_processed(self, message_id: str) -> None:
        self._seen.add(message_id)


class Deduplicator:
    """Combines message-ID and content-hash dedup over a log and the record store."""

    def __init__(self, log: ProcessedLog, record: RecordStore) -> None:
        self._log = log
        self._record = record

    async def message_seen(self, message_id: str) -> bool:
        """Return whether this message ID was already processed."""
        return await self._log.was_processed(message_id)

    async def mark_message(self, message_id: str) -> None:
        """Record this message ID as processed."""
        await self._log.mark_processed(message_id)

    async def document_seen(self, document_id: str) -> bool:
        """Return whether a document with this content hash already exists."""
        return await self._record.get_document(document_id) is not None
