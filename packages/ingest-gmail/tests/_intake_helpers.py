"""Builders for the intake tests (plain functions, not pytest fixtures).

Kept out of a ``conftest.py`` so there is exactly one conftest module name in the repo
(mypy derives test module names from their basename). :func:`make_harness` returns the
wired intake together with the *concrete* fakes, so a test can both drive it and assert on
the fakes' recorded state (``harness.gmail.labeled``, ``harness.review.enqueued`` …)
without fighting the Protocol-typed :class:`IntakeDeps` fields.
"""

from dataclasses import dataclass

from recorded_client import RecordedGmailClient

from pdf_extract_core.testing.fakes import FakeBlobStore, FakeRecordStore, FakeReviewQueue
from pdf_extract_ingest_gmail.config import AuthPolicy, IngestConfig
from pdf_extract_ingest_gmail.dedupe import Deduplicator, InMemoryProcessedLog
from pdf_extract_ingest_gmail.intake import GmailIntake, IntakeDeps


def make_config(
    *,
    forwarder_allowlist: frozenset[str] = frozenset({"client-internal.com"}),
    auth_policy: AuthPolicy | None = None,
) -> IngestConfig:
    return IngestConfig(
        domain_buckets={"acme-vendor.com": "acme", "client-internal.com": "client"},
        forwarder_allowlist=forwarder_allowlist,
        auth_policy=auth_policy or AuthPolicy(),
    )


@dataclass
class Harness:
    """The wired intake plus the concrete fakes behind it, for assertions."""

    intake: GmailIntake
    deps: IntakeDeps
    gmail: RecordedGmailClient
    blob: FakeBlobStore
    record: FakeRecordStore
    review: FakeReviewQueue
    config: IngestConfig


def make_harness(config: IngestConfig | None = None) -> Harness:
    gmail = RecordedGmailClient()
    blob = FakeBlobStore()
    record = FakeRecordStore()
    review = FakeReviewQueue()
    resolved = config or make_config()
    deps = IntakeDeps(
        gmail=gmail,
        blob=blob,
        record=record,
        review=review,
        dedup=Deduplicator(InMemoryProcessedLog(), record),
        config=resolved,
    )
    return Harness(
        intake=GmailIntake(deps),
        deps=deps,
        gmail=gmail,
        blob=blob,
        record=record,
        review=review,
        config=resolved,
    )
