"""Gmail intake for pdf-extract.

Gmail push notifications → SPF/DKIM/DMARC verification → sender-domain bucketing (with
forwarded-mail handling) → dedup → isolated attachment inspection → a typed hand-off of
accepted PDFs to the core, with quarantine and review for everything held back. Gmail is
reached only through the :class:`GmailClient` Protocol, so tests use recorded fixtures.
"""

from pdf_extract_ingest_gmail.attachments import (
    DEFAULT_LIMITS,
    IsolationError,
    IsolationLimits,
    classify,
    probe_attachment,
    run_isolated,
)
from pdf_extract_ingest_gmail.auth import parse_authentication_results
from pdf_extract_ingest_gmail.config import (
    ENV_DELEGATION_SA,
    ENV_INTAKE_ADDRESS,
    ENV_PUBSUB_SUBSCRIPTION,
    ENV_PUBSUB_TOPIC,
    AuthPolicy,
    IngestConfig,
)
from pdf_extract_ingest_gmail.dedupe import Deduplicator, InMemoryProcessedLog, ProcessedLog
from pdf_extract_ingest_gmail.gmail_client import (
    GMAIL_SCOPES,
    GmailClient,
    GmailHistoryNotification,
    GmailWatch,
    GoogleGmailClient,
)
from pdf_extract_ingest_gmail.handoff import handoff_pdf, original_pdf_key
from pdf_extract_ingest_gmail.intake import GmailIntake, IntakeDeps
from pdf_extract_ingest_gmail.message import ParsedMessage, parse_message
from pdf_extract_ingest_gmail.models import (
    Attachment,
    AttachmentDisposition,
    AttachmentKind,
    AttachmentOutcome,
    AuthResults,
    AuthStatus,
    IntakeOutcome,
    MessageDisposition,
    PdfProbe,
)

__version__ = "0.0.0"

__all__ = [
    "DEFAULT_LIMITS",
    "ENV_DELEGATION_SA",
    "ENV_INTAKE_ADDRESS",
    "ENV_PUBSUB_SUBSCRIPTION",
    "ENV_PUBSUB_TOPIC",
    "GMAIL_SCOPES",
    "Attachment",
    "AttachmentDisposition",
    "AttachmentKind",
    "AttachmentOutcome",
    "AuthPolicy",
    "AuthResults",
    "AuthStatus",
    "Deduplicator",
    "GmailClient",
    "GmailHistoryNotification",
    "GmailIntake",
    "GmailWatch",
    "GoogleGmailClient",
    "InMemoryProcessedLog",
    "IngestConfig",
    "IntakeDeps",
    "IntakeOutcome",
    "IsolationError",
    "IsolationLimits",
    "MessageDisposition",
    "ParsedMessage",
    "PdfProbe",
    "ProcessedLog",
    "__version__",
    "classify",
    "handoff_pdf",
    "original_pdf_key",
    "parse_authentication_results",
    "parse_message",
    "probe_attachment",
    "run_isolated",
]
