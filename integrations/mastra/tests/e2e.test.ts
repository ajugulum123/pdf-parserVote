/**
 * End-to-end proof: the real Mastra workflow drives the real Python service (fake adapters,
 * no API keys) over HTTP through a suspend and a resume.
 *
 * `beforeAll` launches the service with `uv run pdf-extract-service` on a free port and
 * waits for health; the test starts the workflow (which escalates the critical invoice
 * number to human review), asserts it suspends, resumes with a reviewer decision, and
 * asserts the run completes with the human-chosen value. `afterAll` stops the service.
 */

import { type ChildProcess, spawn } from 'node:child_process';
import { createServer } from 'node:net';
import type { AddressInfo } from 'node:net';
import { fileURLToPath } from 'node:url';

import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import { HttpServiceClient } from '../src/client.js';
import { createPdfExtractMastra, PIPELINE_WORKFLOW_ID } from '../src/mastra.js';
import type { ReviewItem, WorkflowInput } from '../src/types.js';

const REPO_ROOT = fileURLToPath(new URL('../../..', import.meta.url));

let service: ChildProcess;
let baseUrl = '';
let client: HttpServiceClient;

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const probe = createServer();
    probe.on('error', reject);
    probe.listen(0, '127.0.0.1', () => {
      const { port } = probe.address() as AddressInfo;
      probe.close(() => resolve(port));
    });
  });
}

const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function waitForHealth(c: HttpServiceClient, timeoutMs: number): Promise<boolean> {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (await c.health()) return true;
    await delay(300);
  }
  return false;
}

function workflowInput(): WorkflowInput {
  // A clean page whose text grounds the total and notes but not the invoice number, so the
  // two voters' disagreement on the critical invoice number escalates to a human.
  return {
    document: {
      document_id: `sha256:${'a'.repeat(64)}`,
      client_id: 'client-acme',
      pages: [
        {
          page_number: 1,
          image_width: 1700,
          image_height: 2200,
          dpi: 200,
          text_layer: 'ACME Corp Invoice Total: $1,250.00 notes: paid in full',
          triage: { band: 'clean', score: 0.05, reason: 'clean' },
        },
      ],
      created_at: '2026-01-15T00:00:00Z',
    },
    schema: {
      doc_type: 'invoice',
      version: '1',
      fields: [
        { name: 'invoice_number', type: 'string', normalization: 'trim_casefold', critical: true },
        { name: 'total', type: 'currency', normalization: 'currency', critical: true },
        { name: 'notes', type: 'string', normalization: 'trim_casefold', critical: false },
      ],
    },
    providers: {
      llm_a: {
        values: { invoice_number: 'INV-42', total: '$1,250.00', notes: 'paid in full' },
      },
      llm_b: {
        values: { invoice_number: 'INV-99', total: '$1,250.00', notes: 'paid in full' },
      },
      judge: { accepts: [] },
    },
    blobs: {},
    emailMetadata: {
      message_id: 'm-1',
      sender: 'billing@acme.com',
      sender_domain: 'acme.com',
      spf: 'pass',
      dkim: 'pass',
      dmarc: 'pass',
      subject: 'Invoice',
    },
    allowedDomains: ['acme.com'],
  };
}

beforeAll(async () => {
  const port = await freePort();
  baseUrl = `http://127.0.0.1:${port}`;
  service = spawn('uv', ['run', 'pdf-extract-service'], {
    cwd: REPO_ROOT,
    env: { ...process.env, PDF_EXTRACT_SERVICE_HOST: '127.0.0.1', PDF_EXTRACT_SERVICE_PORT: String(port) },
    detached: true,
    stdio: 'ignore',
  });
  client = new HttpServiceClient({ baseUrl, timeoutMs: 5_000 });
  const healthy = await waitForHealth(client, 60_000);
  if (!healthy) {
    throw new Error('service did not become healthy within 60s');
  }
}, 70_000);

afterAll(async () => {
  if (service?.pid !== undefined) {
    try {
      process.kill(-service.pid, 'SIGTERM');
    } catch {
      service.kill('SIGTERM');
    }
  }
  await delay(200);
});

describe('end-to-end against the real service', () => {
  it('suspends on review and resumes to a human-resolved completion', async () => {
    const mastra = createPdfExtractMastra(client);
    const workflow = mastra.getWorkflow(PIPELINE_WORKFLOW_ID);
    const run = await workflow.createRun();

    const started = await run.start({ inputData: workflowInput() });
    expect(started.status).toBe('suspended');
    if (started.status !== 'suspended') throw new Error('expected suspended');

    const path = started.suspended[0] ?? [];
    const stepId = path[path.length - 1] ?? '';
    const payload = (
      started.suspendPayload as Record<string, { serviceRunId: string; reviewItem: ReviewItem }>
    )[stepId];
    if (!payload) throw new Error('no suspend payload');
    expect(payload.reviewItem.field_name).toBe('invoice_number');
    expect(payload.reviewItem.candidates.sort()).toEqual(['INV-42', 'INV-99']);

    const resumed = await run.resume({
      step: started.suspended[0],
      resumeData: {
        item_id: payload.reviewItem.item_id,
        chosen_value: 'INV-42',
        reviewer_id: 'alex',
        note: 'confirmed against the page',
      },
    });
    expect(resumed.status).toBe('success');
    if (resumed.status !== 'success') throw new Error('expected success');
    expect(resumed.result.status).toBe('completed');
    expect(resumed.result.fields.invoice_number).toBe('INV-42');
    expect(resumed.result.decisionPaths.invoice_number).toBe('human');
    // Accepted fields carry the core's normalized value ("$1,250.00" → "1250").
    expect(resumed.result.fields.total).toBe('1250');
    expect(resumed.result.decisionPaths.total).toBe('accepted');
  }, 30_000);
});
