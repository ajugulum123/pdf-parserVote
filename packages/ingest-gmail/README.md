# pdf-extract-ingest-gmail

Gmail intake service: push notifications (watch + Pub/Sub), SPF/DKIM/DMARC verification,
sender-domain matching, forwarded-mail handling, and deduplication by message ID and PDF
content hash. Attachments are parsed in an isolated process and treated as untrusted. Built
out in Phase 8.
