# pdf-extract-reviewqueue-memory

An asyncio-based, in-memory implementation of the core
`pdf_extract_core.adapters.review.ReviewQueue` interface.

## What it does
- `enqueue(item)` — register a `ReviewItem` for human review; returns its `item_id`
  (idempotent for an id already pending).
- `resolve(item_id, *, chosen_value, reviewer_id, note="")` — record a reviewer's
  decision (including who decided and when) and wake any awaiters. First decision wins.
- `await_decision(item_id, timeout=None)` — wait for the decision, up to `timeout`
  seconds; raises `ReviewPending` if the timeout elapses or the id is unknown.
- `pending_ids()` — ids enqueued but not yet resolved.

## What it needs
- Python 3.11+ and `pdf-extract-core` (for the interface and models). Standard library
  only otherwise — no third-party runtime dependencies, no network, no persistence.

## Scope
State lives in process memory, so it suits tests and single-process development. A
durable, multi-process review queue ships in a later phase.

## Tests
Run from the repo root: `uv run pytest packages/reviewqueue-memory`. The package reuses
the shared `ReviewQueueConformance` suite from `pdf_extract_core.testing`.
