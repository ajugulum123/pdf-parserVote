# @pdf-extract/mastra

The TypeScript **Mastra workflow** that orchestrates the pdf-extract pipeline. It calls the
Python core through the `pdf-extract-service-api` HTTP service (see
`packages/service-api`) rather than reimplementing any extraction logic, and uses Mastra's
**suspend/resume** for the human-review step.

## Workflow

```
intake → domain + auth check → start pipeline → review (suspend/resume) → validate → finalize
```

- **intake** — accepts an already-fetched PDF (a prepared `Document`) plus email metadata;
  does not depend on the Gmail ingestion package's internals.
- **domain + auth check** — gates on the sender-domain allow-list and the pre-computed
  SPF/DKIM/DMARC results. A failure stops the run (quarantine); it never drops silently.
  This is orchestration-level routing, not core extraction logic.
- **start pipeline** — `POST /v1/runs`: the service runs triage → voting → judge → (in-run
  Phase-5) validation in the core, storing the PDF and emitting an audit trail.
- **review** — the suspend/resume seam. While the run is `awaiting_review` the step
  **suspends**, carrying the pending `ReviewItem`; resuming with a reviewer decision posts
  it (`POST /v1/runs/{id}/reviews`) and the run continues. Multiple fields are reviewed one
  at a time, each a separate suspend/resume. The step never spins.
- **validate** — `POST /v1/validate`: runs the Phase-5 core validation rules over the
  settled values as an explicit gate (in-run validation already routes failures to review).
- **finalize** — shapes the result: fields, decision paths and any violations.

Every step sets a `retries` limit; a step that keeps failing stops the run rather than
looping, and review suspends rather than retrying.

## Design

The workflow is built by `createPipelineWorkflow(client)` around an injected
`ServiceClient`, so the same graph runs against a real HTTP service (`HttpServiceClient`)
or a fake in tests. `createPdfExtractMastra(client)` registers it on a `Mastra` instance
under the id `pdf-extract-pipeline`.

## What it needs

- **Node** ≥ 22.13 (pinned in `engines`; `@mastra/core` requires it).
- A running **pdf-extract service** (`uv run pdf-extract-service`). Keyless/local runs use
  the core's fake adapters, so no API keys or network to model providers are required.
- Pinned deps: `@mastra/core@1.81.0`, `zod@3.25.76`; dev: `typescript`, `vitest`, `tsx`.

## Run

```
npm install
npm run typecheck      # tsc --noEmit
npm test               # vitest: unit tests + a real end-to-end
```

`npm test` includes `tests/e2e.test.ts`, which launches the Python service with
`uv run pdf-extract-service` on a free port and drives the real workflow through a suspend
and a resume end to end. The unit tests (`client.test.ts`, `workflow.test.ts`) use an
in-process HTTP stub and a fake client and need no service.
