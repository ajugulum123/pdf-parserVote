/**
 * Workflow behavior with an injected fake client: the suspend/resume review loop, the
 * no-review fast path, the domain-auth quarantine, multi-review sequencing and validation
 * reporting — all deterministic, no network.
 */

import { describe, expect, it } from 'vitest';

import { createPdfExtractMastra, PIPELINE_WORKFLOW_ID } from '../src/mastra.js';
import type { EmailMetadata, ReviewItem, WorkflowInput } from '../src/types.js';
import { FakeServiceClient, type FakeScenario } from './fakeClient.js';

interface SuspendedLike {
  status: string;
  suspended?: string[][];
  suspendPayload?: Record<string, { serviceRunId: string; reviewItem: ReviewItem }>;
}

/** Read the review item a suspended run is waiting on (top-level payload keyed by step id). */
function suspendedReview(result: SuspendedLike): { serviceRunId: string; reviewItem: ReviewItem } {
  if (result.status !== 'suspended' || !result.suspended || !result.suspendPayload) {
    throw new Error(`expected a suspended run, got ${result.status}`);
  }
  const path = result.suspended[0] ?? [];
  const stepId = path[path.length - 1] ?? '';
  const payload = result.suspendPayload[stepId];
  if (!payload) {
    throw new Error(`no suspend payload for step ${stepId}`);
  }
  return payload;
}

const PASSING_EMAIL: EmailMetadata = {
  message_id: 'm-1',
  sender: 'billing@acme.com',
  sender_domain: 'acme.com',
  spf: 'pass',
  dkim: 'pass',
  dmarc: 'pass',
  subject: 'Invoice',
};

function input(overrides: Partial<WorkflowInput> = {}): WorkflowInput {
  return {
    document: {
      document_id: 'sha256:abc',
      client_id: 'client-acme',
      pages: [{ page_number: 1 }],
      created_at: '2026-01-15T00:00:00Z',
    },
    schema: { doc_type: 'invoice', fields: [{ name: 'invoice_number', type: 'string' }] },
    providers: {},
    blobs: {},
    emailMetadata: PASSING_EMAIL,
    allowedDomains: ['acme.com'],
    ...overrides,
  };
}

async function runWorkflow(client: FakeServiceClient) {
  const mastra = createPdfExtractMastra(client);
  const workflow = mastra.getWorkflow(PIPELINE_WORKFLOW_ID);
  return workflow.createRun();
}

describe('pdf-extract workflow', () => {
  it('suspends on human review and resumes to completion', async () => {
    const scenario: FakeScenario = {
      documentId: 'sha256:abc',
      accepted: { total: '$1,250.00', notes: 'paid in full' },
      reviewFields: ['invoice_number'],
    };
    const client = new FakeServiceClient(scenario);
    const run = await runWorkflow(client);

    const started = await run.start({ inputData: input() });
    expect(started.status).toBe('suspended');
    if (started.status !== 'suspended') throw new Error('expected suspended');
    const { reviewItem } = suspendedReview(started);
    expect(reviewItem.item_id).toBe('sha256:abc:review:invoice_number');

    const resumed = await run.resume({
      step: started.suspended[0],
      resumeData: {
        item_id: reviewItem.item_id,
        chosen_value: 'INV-42',
        reviewer_id: 'alex',
        note: 'confirmed',
      },
    });
    expect(resumed.status).toBe('success');
    if (resumed.status !== 'success') throw new Error('expected success');
    expect(resumed.result.status).toBe('completed');
    expect(resumed.result.fields.invoice_number).toBe('INV-42');
    expect(resumed.result.decisionPaths.invoice_number).toBe('human');
    expect(resumed.result.fields.total).toBe('$1,250.00');
    expect(client.reviewCalls).toHaveLength(1);
  });

  it('completes without suspending when no field needs review', async () => {
    const client = new FakeServiceClient({
      documentId: 'sha256:abc',
      accepted: { invoice_number: 'INV-42' },
      reviewFields: [],
    });
    const run = await runWorkflow(client);
    const result = await run.start({ inputData: input() });
    expect(result.status).toBe('success');
    if (result.status !== 'success') throw new Error('expected success');
    expect(result.result.fields.invoice_number).toBe('INV-42');
    expect(client.reviewCalls).toHaveLength(0);
  });

  it('suspends once per field across multiple reviews', async () => {
    const client = new FakeServiceClient({
      documentId: 'sha256:abc',
      accepted: {},
      reviewFields: ['invoice_number', 'total'],
    });
    const run = await runWorkflow(client);

    const first = await run.start({ inputData: input() });
    expect(first.status).toBe('suspended');
    if (first.status !== 'suspended') throw new Error('expected suspended');
    const firstReview = suspendedReview(first).reviewItem;
    expect(firstReview.field_name).toBe('invoice_number');

    const second = await run.resume({
      step: first.suspended[0],
      resumeData: {
        item_id: firstReview.item_id,
        chosen_value: 'INV-42',
        reviewer_id: 'alex',
        note: '',
      },
    });
    expect(second.status).toBe('suspended');
    if (second.status !== 'suspended') throw new Error('expected a second suspension');
    const secondReview = suspendedReview(second).reviewItem;
    expect(secondReview.field_name).toBe('total');

    const done = await run.resume({
      step: second.suspended[0],
      resumeData: {
        item_id: secondReview.item_id,
        chosen_value: '$9.99',
        reviewer_id: 'sam',
        note: '',
      },
    });
    expect(done.status).toBe('success');
    if (done.status !== 'success') throw new Error('expected success');
    expect(done.result.fields.invoice_number).toBe('INV-42');
    expect(done.result.fields.total).toBe('$9.99');
    expect(client.reviewCalls).toHaveLength(2);
  });

  it('quarantines mail that fails authentication', async () => {
    const client = new FakeServiceClient({ documentId: 'sha256:abc', accepted: {}, reviewFields: [] });
    const run = await runWorkflow(client);
    const result = await run.start({
      inputData: input({ emailMetadata: { ...PASSING_EMAIL, dkim: 'fail' } }),
    });
    expect(result.status).toBe('failed');
    expect(client.startCalls).toHaveLength(0);
  });

  it('rejects an unlisted sender domain', async () => {
    const client = new FakeServiceClient({ documentId: 'sha256:abc', accepted: {}, reviewFields: [] });
    const run = await runWorkflow(client);
    const result = await run.start({ inputData: input({ allowedDomains: ['other.com'] }) });
    expect(result.status).toBe('failed');
    expect(client.startCalls).toHaveLength(0);
  });

  it('surfaces validation violations in the final result', async () => {
    const client = new FakeServiceClient({
      documentId: 'sha256:abc',
      accepted: { invoice_number: 'BAD' },
      reviewFields: [],
      validation: { ok: false, issues: ['pattern:invoice_number: bad format'] },
    });
    const run = await runWorkflow(client);
    const result = await run.start({ inputData: input() });
    expect(result.status).toBe('success');
    if (result.status !== 'success') throw new Error('expected success');
    expect(result.result.violations).toContain('pattern:invoice_number: bad format');
    expect(client.validateCalls).toHaveLength(1);
  });
});
