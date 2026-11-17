/**
 * The pdf-extract Mastra workflow.
 *
 * Steps: intake → domain + auth check → start pipeline → review (suspend/resume) →
 * validate → finalize. The heavy lifting (triage, OCR, voting, judge, in-run validation)
 * all happens in the Python core behind the service `startRun` call; this workflow only
 * orchestrates, gates on email authenticity, and drives the human-review suspend/resume
 * loop. Every step sets a retry limit; a step that keeps failing stops the run rather than
 * looping forever, and the review step suspends (it never spins).
 *
 * The workflow is built by {@link createPipelineWorkflow} around an injected
 * {@link ServiceClient}, so the same graph runs against a real HTTP service or a fake.
 */

import { createStep, createWorkflow } from '@mastra/core/workflows';
import { z } from 'zod';

import type { ServiceClient } from './client.js';
import {
  type RunState,
  runStateSchema,
  reviewItemSchema,
  reviewSubmissionSchema,
  validationResponseSchema,
  type WorkflowInput,
  workflowInputSchema,
  workflowOutputSchema,
} from './types.js';

/** Raised when the sending domain fails authentication; the run stops (quarantine). */
export class DomainAuthError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'DomainAuthError';
  }
}

const runStateWrapper = z.object({ runState: runStateSchema });
const validatedWrapper = z.object({
  runState: runStateSchema,
  validation: validationResponseSchema,
});

function finalValues(state: RunState): Record<string, string | null> {
  const out: Record<string, string | null> = {};
  for (const decision of state.audit?.field_decisions ?? []) {
    out[decision.field_name] = decision.final_value;
  }
  return out;
}

function decisionPaths(state: RunState): Record<string, string> {
  const out: Record<string, string> = {};
  for (const decision of state.audit?.field_decisions ?? []) {
    out[decision.field_name] = decision.path;
  }
  return out;
}

export function createPipelineWorkflow(client: ServiceClient) {
  const intake = createStep({
    id: 'intake',
    description: 'Accept an already-fetched PDF (prepared document) plus email metadata.',
    inputSchema: workflowInputSchema,
    outputSchema: workflowInputSchema,
    retries: 1,
    execute: async ({ inputData }) => {
      const doc = inputData.document as { pages?: unknown };
      if (!doc || !Array.isArray(doc.pages) || doc.pages.length === 0) {
        throw new Error('intake: document has no pages');
      }
      return inputData;
    },
  });

  const domainAuth = createStep({
    id: 'domain-auth-check',
    description: 'Gate on sender domain allow-list and SPF/DKIM/DMARC results.',
    inputSchema: workflowInputSchema,
    outputSchema: workflowInputSchema,
    retries: 0,
    execute: async ({ inputData }) => {
      const meta = inputData.emailMetadata;
      const failures: string[] = [];
      if (!inputData.allowedDomains.includes(meta.sender_domain)) {
        failures.push(`sender domain '${meta.sender_domain}' is not allow-listed`);
      }
      for (const [name, result] of [
        ['spf', meta.spf],
        ['dkim', meta.dkim],
        ['dmarc', meta.dmarc],
      ] as const) {
        if (result !== 'pass') {
          failures.push(`${name} did not pass (${result})`);
        }
      }
      if (failures.length > 0) {
        throw new DomainAuthError(`quarantined: ${failures.join('; ')}`);
      }
      return inputData;
    },
  });

  const startPipeline = createStep({
    id: 'start-pipeline',
    description: 'Store the PDF and run triage → voting → judge → validation in the core.',
    inputSchema: workflowInputSchema,
    outputSchema: runStateWrapper,
    retries: 2,
    execute: async ({ inputData }) => {
      const runState = await client.startRun({
        document: inputData.document,
        schema: inputData.schema,
        providers: inputData.providers,
        ruleset: inputData.ruleset,
        blobs: inputData.blobs,
      });
      return { runState };
    },
  });

  const review = createStep({
    id: 'review',
    description: 'Suspend while a field awaits a human; resume with the reviewer decision.',
    inputSchema: runStateWrapper,
    outputSchema: runStateWrapper,
    resumeSchema: reviewSubmissionSchema,
    suspendSchema: z.object({ serviceRunId: z.string(), reviewItem: reviewItemSchema }),
    retries: 2,
    execute: async ({ inputData, resumeData, suspend }) => {
      let state = inputData.runState;
      if (resumeData) {
        state = await client.submitReview(state.run_id, resumeData);
      }
      if (state.status === 'awaiting_review') {
        const pending = state.pending_reviews[0];
        if (!pending) {
          throw new Error('run is awaiting_review but exposes no pending review item');
        }
        return await suspend({ serviceRunId: state.run_id, reviewItem: pending });
      }
      return { runState: state };
    },
  });

  const validate = createStep({
    id: 'validate',
    description: 'Run the Phase-5 core validation rules over the settled field values.',
    inputSchema: runStateWrapper,
    outputSchema: validatedWrapper,
    retries: 2,
    execute: async ({ inputData, getInitData }) => {
      const { runState } = inputData;
      if (runState.status !== 'completed' || runState.audit === null) {
        return { runState, validation: { ok: true, issues: [] } };
      }
      const init = getInitData<WorkflowInput>();
      const validation = await client.validate({
        schema: init.schema,
        values: finalValues(runState),
        ruleset: init.ruleset,
      });
      return { runState, validation };
    },
  });

  const finalize = createStep({
    id: 'finalize',
    description: 'Shape the final result: fields, decision paths and any violations.',
    inputSchema: validatedWrapper,
    outputSchema: workflowOutputSchema,
    retries: 0,
    execute: async ({ inputData }) => {
      const { runState, validation } = inputData;
      return {
        documentId: runState.audit?.document_id ?? '',
        status: runState.status,
        fields: finalValues(runState),
        decisionPaths: decisionPaths(runState),
        violations: validation.issues,
      };
    },
  });

  const workflow = createWorkflow({
    id: 'pdf-extract-pipeline',
    inputSchema: workflowInputSchema,
    outputSchema: workflowOutputSchema,
  })
    .then(intake)
    .then(domainAuth)
    .then(startPipeline)
    .then(review)
    .then(validate)
    .then(finalize)
    .commit();

  return workflow;
}
