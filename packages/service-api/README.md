# pdf-extract-service-api

A small async HTTP service that runs the `pdf_extract_core` pipeline and exposes the
human-review step as a **suspend/resume** seam over HTTP. It is the bridge the TypeScript
Mastra workflow (`integrations/mastra`) calls so orchestration never reimplements any core
logic.

## What it does

The core's `pipeline.run(document, schema, deps)` is one async call that **blocks** on a
human whenever a field falls through the voting gate and the judge to review. This service
runs that call on a background task and turns the block into an HTTP-visible state:

- start a run → it executes until it either completes or **parks on a pending review**;
- while parked, the run reports `awaiting_review` with the pending `ReviewItem`s;
- submitting a reviewer decision resolves the item and lets the run **resume** to the next
  review or to completion.

The service holds **no business logic**: triage, voting, grounding, the judge and the
human-review routing all live in `pdf_extract_core`. This layer only wires adapters, starts
the run, and exposes the review seam.

## Endpoints

| Method & path | Purpose |
| --- | --- |
| `GET /healthz` | liveness |
| `POST /v1/runs` | start a run; returns its settled `RunState` |
| `GET /v1/runs/{run_id}` | current `RunState` |
| `POST /v1/runs/{run_id}/reviews` | resolve a pending review; returns the new `RunState` |
| `POST /v1/validate` | run the Phase-5 core validation rules over a set of settled values |

`RunState.status` is one of `running`, `awaiting_review`, `completed`, `failed`. The run
request carries the already-prepared `Document`, the `FieldSchema`, an optional validation
`ruleset`, optional base64 `blobs` to seed the blob store, and — for keyless local runs — a
`providers` script of canned voter / judge outputs.

Phase-5 validation runs **inside** the pipeline when the run request carries a `ruleset`:
a failing rule routes the field (or document) to the same review queue, so validation
failures suspend and resume exactly like a judge escalation. `POST /v1/validate` is the
stateless form of the same core rules, for an explicit post-run validation gate.

## What it needs

- **Keyless by default.** Runs use the in-memory fakes from `pdf_extract_core.testing`
  plus the real `InMemoryReviewQueue`, so no API keys or network are required. Real
  provider adapters (Anthropic, Gemini, Tesseract, …) wire in from the environment once
  keys exist, replacing the fakes behind the same `PipelineDeps` seam.

## Run it

```
uv run pdf-extract-service          # serves on 127.0.0.1:8099 by default
# PDF_EXTRACT_SERVICE_HOST / PDF_EXTRACT_SERVICE_PORT override host/port
```

## Tests

```
uv run pytest packages/service-api
```

Tests drive the app with the FastAPI `TestClient` (no network) through a full
start → suspend → resume → complete cycle, and reuse the shared
`pdf_extract_core.testing.conformance.ReviewQueueConformance` suite for the review queue
the service bundles.
